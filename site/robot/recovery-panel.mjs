// Render only the measured phase. No date-specific choices are in the receipt.
const $ = id => document.getElementById(id);

export function checkRecoveryPower(seal, power, pending) {
  if (power.banks?.length !== 2 || seal.minimum_off_ms !== 5000) throw Error('integrity');
  for (const [i, v] of power.banks.entries()) {
    const torn = pending && i === 1;
    if (v.slot !== i+1 || v.cmp_exit !== Number(torn) ||
        v.archive_sha256 !== (torn ? seal.pending_sha256 : seal.pins[i]) ||
        !Number.isSafeInteger(v.off_ns) || v.off_ns < seal.minimum_off_ms * 1e6 ||
        v.off_transfer_refused !== true || v.power_on_status !== 0 || v.power_on_jedec !== 'EF 40 15')
      throw Error('integrity');
  }
}

export function showRecovery(power, pending, t) {
  $('recoveryPanel').hidden = $('recoveryDoc').hidden = $('firstFile').hidden = $('detach').hidden = false;
  $('dayPanel').classList.add('pair');
  $(pending ? 'afterCut' : 'afterWrite').setAttribute('aria-current', 'step');
  $('phaseNote').textContent = pending
    ? t('第二片写到一半断电。凭据与断点吻合，只读第一片的三天记录。',
        'Power failed while writing chip 02. The checkpoint matches. Only the first three days are available.')
    : t('第二槽换上空白软件芯片，重写第四天。两片都通过了整片比对。',
        'Day four was rewritten to a blank replacement in slot 02. Both cold images match.');
  $('dayHint').textContent = t('切换阶段时保留物品。','Switch stages to compare the same item.');
  $('supply').textContent = pending ? t('写入时断电','Mid-write cut') : t('重写后断电','After rewrite');
  $('bankFile').textContent = pending ? t('半写片（.gz）↓','Partial chip (.gz) ↓') : t('第 2 片（.gz）↓','Chip 02 (.gz) ↓');
  $('historyTitle').textContent = pending ? t('写入中断 · 与完整目标比对','Interrupted write · compared to full images')
    : t('换空白片重写 · 与完整目标比对','After replacement · compared to full images');
  $('versions').classList.add('two');
  for (const v of power.banks) {
    const li = document.createElement('li'), value = document.createElement('span');
    const label = v.cmp_exit ? t('未提交 · 拒读','Uncommitted · blocked') : t('一致','Match');
    value.textContent = (v.off_ns / 1e9).toFixed(9) + ' s · cmp ' + v.cmp_exit;
    li.classList.toggle('partial', v.cmp_exit !== 0);
    li.append('NOR 0' + v.slot + ' · ' + label, value);
    $('versions').append(li);
  }
  if (pending) {
    const unavailable = document.createElement('div');
    unavailable.className = 'unavailable';
    unavailable.textContent = t('第四天 · 未提交','Day 4 · Not committed');
    $('dates').append(unavailable);
  }
}

export function phaseLinks(word, en) {
  const params = new URLSearchParams({case:'recovery', word});
  if (en) params.set('lang', 'en');
  $('afterCut').href = '?' + params;
  params.set('phase', 'restored');
  $('afterWrite').href = '?' + params;
}
