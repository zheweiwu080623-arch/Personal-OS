export async function mount(el, ctx = {}) {
  ctx.workspace?.setContext?.({ domain: 'code', project_ref: null, task_ref: null, workflow_run_ref: null, artifact_ref: null, view: 'tasks' }, { replace: true, syncHash: true });
  el.innerHTML = `<div class="domain-stub">
    <aside><b>Code Tasks</b><div class="ds-empty">尚无编程任务</div></aside>
    <main><span class="ds-boundary">Unavailable · TaskHandler 尚未接入</span><h2>Code</h2><p>统一任务入口与 TaskEnvelope 契约槽位已预留。本轮不越界接入代码执行、仓库写入或 IDE 自动化。</p><code>task_type: "code" → CodeTaskHandler (reserved)</code></main>
    <aside><b>当前进度</b><ul><li>领域入口已注册</li><li>状态徽章 SDK 已接入</li><li>执行器：尚未实现</li></ul></aside>
  </div>`;
}
