let workflow = null;
const $ = (id) => document.getElementById(id);

$('workflowFile').addEventListener('change', async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  try { workflow = JSON.parse(await file.text()); $('workflowName').textContent = file.name; $('formMessage').textContent = ''; }
  catch { workflow = null; $('formMessage').textContent = '工作流 JSON 无法解析'; }
});

async function health() {
  if ($('backend').value === 'runninghub') {
    const ready = $('runninghubApiKey').value && $('workflowId').value;
    $('comfyStatus').className = ready ? 'status ok' : 'status neutral';
    $('comfyStatus').textContent = ready ? '配置完整，首次任务将验证' : '请填写Key和Workflow ID';
    return;
  }
  const status = $('comfyStatus'); status.className = 'status neutral'; status.textContent = '检测中…';
  try {
    const response = await fetch('/api/comfy/health', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({url:$('comfyUrl').value})});
    const result = await response.json(); if (!response.ok) throw new Error(result.error);
    status.className = 'status ok'; status.textContent = 'ComfyUI 已连接';
  } catch (error) { status.className = 'status bad'; status.textContent = 'ComfyUI 不可用'; $('formMessage').textContent = error.message; }
}

async function loadJobs() {
  const jobs = await fetch('/api/jobs').then(r => r.json());
  $('jobCount').textContent = jobs.length;
  $('acceptedCount').textContent = jobs.reduce((n,j) => n + (j.accepted || 0), 0);
  $('runningCount').textContent = jobs.filter(j => ['queued','running'].includes(j.status)).length;
  $('jobs').innerHTML = jobs.length ? jobs.map(jobCard).join('') : '<div class="empty">还没有生成任务</div>';
}

function jobCard(job) {
  const pct = job.total ? Math.round(100 * job.completed / job.total) : 0;
  const statusClass = job.status.startsWith('completed') ? 'completed' : job.status;
  const error = job.errors?.length ? `<div class="errors">${escapeHtml(job.errors.at(-1))}</div>` : '';
  return `<article class="job"><div class="job-head"><span class="job-id">${job.id}</span><span class="pill ${statusClass}">${job.status}</span></div><div class="progress"><i style="width:${pct}%"></i></div><div class="job-meta"><span>${job.completed}/${job.total} · ${pct}%</span><span>通过 ${job.accepted} · 失败 ${job.failed}</span></div>${error}</article>`;
}
function escapeHtml(value) { const el=document.createElement('div'); el.textContent=value; return el.innerHTML; }

$('jobForm').addEventListener('submit', async (event) => {
  event.preventDefault(); const message = $('formMessage'); message.textContent = '';
  const backend = $('backend').value;
  if (backend === 'comfy' && !workflow) { message.textContent = '本地ComfyUI模式请先导入API-format工作流'; return; }
  if (backend === 'runninghub' && (!$('runninghubApiKey').value || !$('workflowId').value)) { message.textContent = '请填写RunningHub API Key和Workflow ID'; return; }
  if (backend === 'runninghub') {
    try {
      const parsed = new URL($('runninghubUrl').value);
      if (parsed.pathname !== '/' && parsed.pathname !== '') {
        $('runninghubUrl').value = parsed.origin;
        message.textContent = `已将RunningHub地址自动纠正为 ${parsed.origin}，请再次确认后提交`;
        return;
      }
    } catch { message.textContent = 'RunningHub地址无效，应填写 https://www.runninghub.cn'; return; }
  }
  try {
    const payload = {
      backend, comfy_url:$('comfyUrl').value, workflow, runninghub_url:$('runninghubUrl').value,
      runninghub_api_key:$('runninghubApiKey').value, workflow_id:$('workflowId').value.trim(), instance_type:$('instanceType').value,
      bindings:JSON.parse($('bindings').value), samples:Number($('samples').value),
      base_seed:Number($('baseSeed').value), width:Number($('width').value), height:Number($('height').value),
      classes:$('classes').value.split(',').map(v=>v.trim()).filter(Boolean), defect_size:{min:Number($('sizeMin').value),max:Number($('sizeMax').value)},
      positive_prompt:$('positive').value, negative_prompt:$('negative').value, mask_shape:'ellipse', timeout:300
    };
    const response = await fetch('/api/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const result = await response.json(); if (!response.ok) throw new Error(result.error);
    message.style.color='var(--green)'; message.textContent=`任务 ${result.id} 已启动`; $('runninghubApiKey').value=''; await loadJobs();
  } catch(error) { message.style.color='var(--red)'; message.textContent=error.message; }
});

$('healthBtn').addEventListener('click', health); $('refreshBtn').addEventListener('click', loadJobs);
$('backend').addEventListener('change', () => { const local=$('backend').value==='comfy'; $('comfyFields').hidden=!local; $('runninghubFields').hidden=local; $('comfyStatus').className='status neutral'; $('comfyStatus').textContent=local?'ComfyUI 未检测':'RunningHub 待配置'; });
loadJobs(); setInterval(loadJobs, 3000);
