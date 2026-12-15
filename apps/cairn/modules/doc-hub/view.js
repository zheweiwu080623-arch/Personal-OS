export async function mount(el, ctx = {}) {
  ctx.workspace?.setContext?.({ domain: 'doc', project_ref: null, task_ref: null, workflow_run_ref: null, artifact_ref: null, view: 'tasks' }, { replace: true, syncHash: true });
  el.innerHTML = `<div class="domain-stub">
    <aside><b>Doc Tasks</b><div class="ds-empty">尚无文档任务</div></aside>
    <main><span class="ds-boundary">Unavailable · TaskHandler 尚未接入</span><h2>Doc</h2><p>统一任务入口与 TaskEnvelope 契约槽位已预留。本轮不写入文档提供方，也不伪造生成状态。</p><code>task_type: "document" → DocumentTaskHandler (reserved)</code></main>
    <aside><b>当前进度</b><ul><li>领域入口已注册</li><li>状态徽章 SDK 已接入</li><li>执行器：尚未实现</li></ul></aside>
  </div>`;
}
