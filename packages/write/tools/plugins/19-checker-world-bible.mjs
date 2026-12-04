/**
 * 19-checker-world-bible.mjs
 *
 * 世界观 SSOT 机读投影校验器插件（《格物录》）
 * 写法对齐 18-checker-dse.mjs / 16-checker-rules.mjs：
 *   - inject: ['config', 'runner', 'checkers']
 *   - run(projectIds) 直接 return ctx.runner.run(...)，不做二次包装
 *     因为 runner 解析出的 stdout 已是 checker_protocol 标准结果对象
 *   - register id 以 checker- 前缀的插件名对应（metrics.py 按 cordis.yml 的 id 计数）
 *
 * 编号说明：17 已被 prose-style、18 已被 dse 占用，故用 19。
 */

export const CheckerWorldBible = {
  name: 'checker-world-bible',
  inject: ['config', 'runner', 'checkers'],
  apply(ctx, config = {}) {
    const adapter = config.adapter || './tools/checkers/world_bible_check.py'
    const target = config.target || './格物录/世界观SSOT.json'
    const schema = config.schema || './格物录/世界观字段规范.json'

    // projectIds 由 30-cli.mjs 传入；本检查器是单项目（格物录），按仓根相对路径定位，忽略该参数
    async function run(projectIds = []) {
      return ctx.runner.run(
        'world-bible',
        adapter,
        ['--target', target, '--schema', schema],
        { cwd: ctx.config.root },
      )
    }

    ctx.checkers.register({
      id: 'world-bible',
      name: '世界观 SSOT 机读投影（七规则／五硬约束／双线／台账链／冻结纪律）',
      run,
    })
  },
}

export default CheckerWorldBible
