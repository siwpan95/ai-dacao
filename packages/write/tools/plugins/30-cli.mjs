/**
 * 插件 30 · cli —— 统一命令行入口
 *
 * 全仓工具链的**唯一入口**：
 *   node tools/cli.mjs <命令> [参数]
 *
 * 命令：
 *   check [项目id...]     跑全部检查器（默认）
 *   check <检查器id>      只跑某个检查器（doc-review / package / consistency）
 *   list                  列出插件、项目、检查器
 *   doctor                环境自检（解释器、插件、路径可达性）
 *   pkm build             重建 PKM 索引 + 图谱 + MOC
 *   pkm search <关键词>   全文检索（中文二元组切分）
 *   pkm links <文档路径>  查文档的出链 / 入链
 *   pkm graph             图谱统计
 *   pkm doctor            PKM 环境自检
 *
 * 退出码：0 无 ERROR ／ 1 有 ERROR ／ 2 参数或环境故障
 */
import path from 'node:path'
import fs from 'node:fs'
import { readPluginIds } from '../capabilities.mjs'

/**
 * 检查档位：同一批检查器按「耗时与归属」分三档。
 *
 * 为什么分档：全量 21.2 s 里 76% 与内容质量无关（dse 8.3 s 是子进程起 CLI，
 * sync 5.8 s 在查 git 远端）。内容流水线的放行门只需要 fast 档；
 * deep 与 hygiene 交给 CI 与手动检查，避免每次生成都等 21 秒。
 *
 * 档位是**显式白名单**，新增检查器必须手动归入某档，不会因为漏登记
 * 而悄悄逃过放行门——这正是廓者未名夜「不在扫描视角内的通过等于闸门失效」那条教训。
 */
const LEVELS = {
  fast: ['package', 'doc-review', 'consistency', 'pkm', 'rules', 'world-bible', 'prose-style'],
  deep: ['dse'],
  hygiene: ['sync'],
}

export const Cli = {
  name: 'cli',
  inject: ['config', 'projects', 'runner', 'report', 'checkers', 'pkm'],

  apply(ctx, config = {}) {
    const { root } = ctx.config

    /** 已注册的检查器（由各检查器插件 push 进 ctx.checkers） */
    function collectCheckers() {
      return ctx.checkers.list()
    }

    async function main(argv = process.argv.slice(2)) {
      const cmd = argv[0] || config.default || 'check'
      const rest = argv.slice(1)

      if (cmd === 'list') {
        // 能力清单取自 cordis.yml（唯一真理源），不再用 Object.keys(ctx)——
        // 后者在 cordis 4 的 ctx 上取不到插件键，历史输出为空行。
        const ids = readPluginIds(root)
        ctx.logger.info('插件（%d）：%s', ids.length, ids.join(', '))
        ctx.logger.info('项目：%s', ctx.projects.list().map(
          (p) => `${p.id}(${p.available ? '可用' : '不可用'})`).join(', '))
        ctx.logger.info('检查器：\n  %s', collectCheckers().map(
          (c) => `${c.id} —— ${c.name}`).join('\n  '))
        return 0
      }

      if (cmd === 'doctor') {
        return doctor()
      }

      // ---- python：输出工具链实际使用的解释器路径 ----
      // bootstrap 需要用**同一个**解释器装 Python 依赖。
      // 各自探测解释器会装错地方（本机实测：bootstrap 探测到 PATH 上的
      // E 盘 Python，Cordis 实际用 WorkBuddy 托管的 envs/default —— 依赖装错
      // ⇒ 闸门侧 dse_core 不可导入 ⇒ 增强层检查器降级）。
      // 故此处由 Cordis 单一真理源输出路径，bootstrap 直接取用。
      //
      // 路径写 **stderr** 而非 stdout：cordis logger 写 stdout，混在一起
      // 会让调用方拿到多行垃圾。约定「stdout 是数据通道，诊断走 stderr」
      // （与 tools/checker_protocol.py 同源）。
      if (cmd === 'python') {
        process.stderr.write(ctx.config.python + '\n')
        return 0
      }

      // ---- PKM 子命令族：pkm build / search / links / graph / doctor ----
      if (cmd === 'pkm') {
        return await pkmCommand(rest)
      }

      if (cmd !== 'check') {
        ctx.logger.error('未知命令：%s（可用：check / list / doctor / pkm / python）', cmd)
        return 2
      }

      const checkers = collectCheckers()
      if (!checkers.length) {
        ctx.logger.error('没有可用检查器')
        return 2
      }

      // 参数优先级：--level 档位 > 检查器 id（可多个）> 项目 id
      const levelToken = rest.find((a) => a === '--level' || a.startsWith('--level='))
      let level = null
      if (levelToken) {
        level = levelToken.includes('=') ? levelToken.split('=')[1] : rest[rest.indexOf(levelToken) + 1]
      }
      if (level === 'all') level = null
      if (level && !LEVELS[level]) {
        ctx.logger.error('未知档位：%s（可用：%s；不传即全量）',
          level, Object.keys(LEVELS).join(' / '))
        return 2
      }

      const consumed = new Set([levelToken])
      if (levelToken === '--level') consumed.add(levelToken ? rest[rest.indexOf(levelToken) + 1] : null)
      const wanted = rest.filter((a) => !a.startsWith('-') && !consumed.has(a))
      const byId = new Map(checkers.map((c) => [c.id, c]))
      const isCheckerArg = wanted.length > 0 && wanted.every((w) => byId.has(w))
      const levelIds = level ? LEVELS[level] : null
      const selected = levelIds
        ? checkers.filter((c) => levelIds.includes(c.id))
        : (isCheckerArg ? wanted.map((w) => byId.get(w)) : checkers)
      const projectIds = isCheckerArg || levelIds ? [] : wanted

      if (levelIds && selected.length !== levelIds.length) {
        const missingIds = levelIds.filter((id) => !selected.some((c) => c.id === id))
        ctx.logger.warn('档位 %s 声明了 %d 个检查器，实际注册 %d 个；缺：%s',
          level, levelIds.length, selected.length, missingIds.join(', '))
      }

      // 检查器之间互不依赖：各自 spawn 独立 Python 子进程，产物由 report 统一汇总。
      // 串行改并行后 fast 档从 4.5 s 降到约 2 s（受最慢的 consistency 限制）。
      // 并发度限制为 4：本机 9 个检查器同时起会争 IO，反而更慢。
      const results = new Array(selected.length)
      const limit = Math.min(4, selected.length)
      let cursor = 0
      async function worker() {
        while (cursor < selected.length) {
          const index = cursor++
          const c = selected[index]
          ctx.logger.info('── 运行检查器 %s ──', c.id)
          results[index] = await c.run(projectIds)
        }
      }
      await Promise.all(Array.from({ length: limit }, () => worker()))

      const { mdPath, jsonPath, counts, gate } = ctx.report.write(results, {
        partial: !!levelIds || isCheckerArg,
        root,
        expectedCheckers: selected.map((c) => c.id),
      })
      ctx.logger.info('汇总报告：%s', mdPath)
      ctx.logger.info('机读 JSON：%s', jsonPath)
      ctx.logger.info('合计：错误 %d ／ 警告 %d ／ 提示 %d',
        counts.error, counts.warn, counts.info)
      ctx.logger.info('放行判定：%s（条件 %d 条，降级项 %d 条）',
        gate.status, gate.conditions.length, gate.degraded.length)

      if (counts.error) {
        ctx.logger.error('存在 %d 条 ERROR', counts.error)
        return 1
      }
      // 放行判据不再只看 ERROR：能力缺失、检查器未运行同样阻断
      if (!gate.pass) {
        ctx.logger.error('放行条件未满足：%s',
          gate.degraded.join('；') || '见报告 gate.conditions')
        return 1
      }
      // 同步状态未确认：不阻断本地检查，但绝不报「已同步 / ✅ 通过」
      if (gate.status === 'DEGRADED') {
        ctx.logger.warn('同步状态未确认（%d 项），不得视为「已同步」', gate.degraded.length)
      }
      return 0
    }

    function doctor() {
      const cfg = ctx.config
      let bad = 0
      ctx.logger.info('仓根：%s', cfg.root)
      ctx.logger.info('Python：%s', cfg.python)
      try {
        const ok = fs.existsSync(cfg.python) || !path.isAbsolute(cfg.python)
        ctx.logger.info('  解释器可达：%s', ok ? '是' : '否')
        if (!ok) bad++
      } catch { bad++ }

      for (const p of ctx.projects.list()) {
        ctx.logger.info('项目 %s（%s）：%s', p.id, p.name,
          p.available ? '可用' : `不可用 —— ${p.missing.join('；')}`)
        if (!p.available) bad++
      }
      for (const c of collectCheckers()) {
        ctx.logger.info('检查器 %s：已注册', c.id)
      }
      ctx.logger.info(bad ? '环境自检：%d 项异常' : '环境自检：全部正常', bad)
      return bad ? 1 : 0
    }

    /**
     * PKM 子命令族 —— 知识连接层的对外入口。
     *
     *   pkm build          重建索引 + 图谱 + MOC
     *   pkm search <词>    全文检索（中文二元组切分）
     *   pkm links <路径>   查出链 / 入链
     *   pkm graph          图谱统计
     *   pkm doctor         PKM 环境自检
     */
    async function pkmCommand(args = []) {
      if (!ctx.pkm) {
        ctx.logger.error('PKM 服务未就绪（检查 tools/cordis.yml 的 pkm 条目）')
        return 2
      }
      const sub = args[0] || 'build'
      const rest = args.slice(1)

      if (sub === 'build') {
        const r = await ctx.pkm.build()
        if (!r.ok) {
          ctx.logger.error('PKM build 失败：%s', r.error || r.stderr || `exit=${r.exitCode}`)
          return r.exitCode || 2
        }
        if (r.stderr) ctx.logger.info('%s', r.stderr.trim())
        return 0
      }

      if (sub === 'search') {
        const query = rest.filter((a) => !a.startsWith('-')).join(' ')
        if (!query) {
          ctx.logger.error('用法：node tools/host.mjs pkm search <关键词>')
          return 2
        }
        const r = await ctx.pkm.search(query, { limit: 20 })
        for (const hit of r.results) {
          // 注意：cordis logger 用 util.format，**不支持** printf 的 %8.3f
          ctx.logger.info('%s  %s', hit.score.toFixed(3).padStart(8), hit.path)
          ctx.logger.info('         %s  [%s/%s]', hit.title, hit.project, hit.doc_type)
        }
        ctx.logger.info('命中 %d 条（查询：%s）', r.results.length, query)
        return r.results.length ? 0 : 1
      }

      if (sub === 'links') {
        const target = rest.filter((a) => !a.startsWith('-')).join(' ')
        if (!target) {
          ctx.logger.error('用法：node tools/host.mjs pkm links <文档路径>')
          return 2
        }
        const r = await ctx.pkm.links(target)
        if (!r.ok) {
          ctx.logger.error('查询失败：%s', r.error || r.stderr.trim())
          return r.exitCode || 1
        }
        process.stdout.write(r.text)
        return 0
      }

      if (sub === 'graph') {
        const r = await ctx.pkm.graph()
        if (!r.ok) {
          ctx.logger.error('读取图谱失败：%s', r.error || r.stderr.trim())
          return r.exitCode || 2
        }
        process.stdout.write(JSON.stringify(r.data, null, 1) + '\n')
        return 0
      }

      if (sub === 'doctor') {
        const r = await ctx.pkm.doctor()
        process.stdout.write(r.stdout || '')
        return r.exitCode === 0 ? 0 : 1
      }

      ctx.logger.error('未知 pkm 子命令：%s（可用：build / search / links / graph / doctor）', sub)
      return 2
    }

    ctx.provide('cli', { main, collectCheckers })
    ctx.logger.info('cli: 命令 %s / list / doctor', config.default || 'check')
  },
}

export default Cli
