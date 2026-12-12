// The log below is for inspection only. It supplies no trial or movement to the robot.
import {digest} from './reader.mjs?v=days';

const $ = id => document.getElementById('sam-' + id);
const en = new URLSearchParams(location.search).get('lang') === 'en';
const t = (zh,english) => en ? english : zh;
const pin = '1711604f8f42be55bc171d68bc5646a981ab979d276d4d1e251fd664094d2470';

async function verified(file, hash) {
  const response = await fetch(new URL('sam/' + file, import.meta.url));
  if (!response.ok) throw Error('missing');
  const bytes = new Uint8Array(await response.arrayBuffer());
  if (await digest(bytes) !== hash) throw Error('integrity');
  return new TextDecoder().decode(bytes);
}

async function mount() {
  const score = JSON.parse(await verified('score.json', pin));
  const raw = await verified('runs.jsonl', score.ledger_sha256);
  const rows = raw.trim().split('\n').map(line => JSON.parse(line)).filter(r => r.power);
  if (!score.passed || rows.length !== score.outages) throw Error('integrity');
  const repairs = rows.filter(r => r.replaced);
  $('old').textContent = score.random_exact + ' / ' + score.random_distinct;
  $('repair').textContent = score.recoveries + ' / ' + repairs.length;
  $('bad').textContent = score.damaged_outputs;
  $('status').textContent = t(
    '软件检查通过。拖动滑杆查看合成台架的断电记录。前三天先保存，第四天提交后才可回放。',
    'Software checks passed. Explore the synthetic test log. Day four stays unavailable until the host commits it.');
  const slider = $('run');
  slider.max = rows.length;
  function inspect() {
    const r = rows[Number(slider.value)-1];
    $('prev').disabled = slider.value === slider.min;
    $('next').disabled = slider.value === slider.max;
    $('position').textContent = slider.value + ' / ' + rows.length;
    $('address').textContent = r.address == null ? '—' : r.address.toLocaleString('en-US');
    $('time').textContent = (r.power[1].off_ns/1e9).toFixed(9) + ' s';
    $('cmp').textContent = r.cmp.join(' / ');
    let text;
    if (r.replaced) {
      const fault = r.case.startsWith('flip') ? t('翻位','bit flip') : t('拔片','disconnected');
      text = 'NOR 0' + r.replaced + ' · ' + fault + t('。整组先停下，换空白片并从备份恢复四天记录。',
        '. The pair was blocked. A blank replacement restored all four days from backup.');
    } else if (r.version === 2) {
      text = t('冷读、备份核验和主机提交完成。四天记录均可见。',
               'Cold read and backup checks finished. The host committed all four days.');
    } else if (r.case === 'commit-half') {
      text = t('提交页只写了一半，整片字节却已一致。主机还没提交，sam 只能看到前三天。',
               'Half the commit page was written. Both images match, but sam sees only three days until the host commits.');
    } else if (r.case === 'before-publish') {
      text = t('两片字节都一致，主机还没提交。sam 只看得到前三天。',
               'Both images match, but the host has not committed. sam sees only the first three days.');
    } else {
      text = t('第二片写入中断。第一片完整，sam 只看得到前三天。',
               'Writing chip 02 stopped. Chip 01 is intact. sam sees only the first three days.');
    }
    $('read').textContent = text;
    slider.setAttribute('aria-valuetext', $('position').textContent + ' · ' + text);
  }
  $('prev').onclick = () => { slider.stepDown(); inspect(); };
  $('next').onclick = () => { slider.stepUp(); inspect(); };
  slider.oninput = inspect;
  inspect();
  $('data').hidden = false;
}
mount().catch(() => {
  $('status').textContent = t('断电记录核验失败，暂不显示统计。','Storage log verification failed. Results are hidden.');
});
