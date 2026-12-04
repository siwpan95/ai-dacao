import pathlib

p = pathlib.Path('G:/repos/ai-dacao/stack/services/peasy_service.py')
t = p.read_text(encoding='utf-8')

old = '''    def train_reviewer(self, human_dir: str, machine_file: str, epochs: int = 60) -> dict:
        dataset = self._dataset()'''
new = '''    def _gold(self) -> dict:
        """跑一次金标，拿当前现役模型的真实指标。

        为什么用子进程而不是 import：eval_gold 里带着「金标 → 指标」的完整口径
        （规则门、ECE、tokenizer 标记），复制一份到服务里迟早会漂移。
        """
        import subprocess

        result = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "eval_gold.py")],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        for line in reversed((result.stdout or "").splitlines()):
            if line.startswith("{"):
                return json.loads(line)
        return {"accuracy": 0.0, "error": (result.stderr or "")[-200:]}

    def train_reviewer(self, human_dir: str, machine_file: str, epochs: int = 60) -> dict:
        # 训练前先量一次金标：训练会改变现役模型，事后无法再测「旧模型」的指标。
        before = self._gold()
        dataset = self._dataset()'''
assert old in t
t = t.replace(old, new, 1)

old2 = '''        result = self.quality.train(str(dataset), {"epochs": epochs, "modes": list(modes)})
        metrics = result.get("metrics") or {}'''
new2 = '''        result = self.quality.train(str(dataset), {"epochs": epochs, "modes": list(modes)})
        metrics = result.get("metrics") or {}

        # 晋升否决：peasy 的 train() 用验证集择优，而验证集来自同一份构造数据集，
        # 与金标不同源。实测出现过「val 0.874 / test 0.888 但金标 0.781 → 0.750」的晋级，
        # 等于每次跑 pipeline 都可能悄悄换掉一个更差的现役模型。
        # 所以本仓加一道金标门：新模型的金标准确率低于旧模型（容差 0.005）就回滚。
        rejected = None
        if result.get("promoted"):
            after = self._gold()
            if after.get("accuracy", 0.0) + 0.005 < before.get("accuracy", 0.0):
                from easy_ai.packs.quality.model_store import rollback

                rolled = rollback(MODEL_DIR)
                rejected = {
                    "before_accuracy": before.get("accuracy"),
                    "after_accuracy": after.get("accuracy"),
                    "before_version": before.get("model_version"),
                    "after_version": after.get("model_version"),
                    "rolled_back_to": (rolled or {}).get("version"),
                }
                result["promoted"] = False
                result["rejected_by_gold"] = rejected'''
assert old2 in t
t = t.replace(old2, new2, 1)

old3 = '''            "promoted": result.get("promoted", False),
            "version": result.get("version", ""),'''
new3 = '''            "promoted": result.get("promoted", False),
            "rejected_by_gold": rejected,
            "gold_before": before.get("accuracy"),
            "version": result.get("version", ""),'''
assert old3 in t
t = t.replace(old3, new3, 1)
p.write_text(t, encoding='utf-8', newline='\n')
print('gold gate ok')
