// View-only measurements. No answers or date associations come from the power receipt.
const $ = id => document.getElementById(id);
export function checkPairReceipt(seal, power) {
  if (power.banks?.length !== 2 || seal.pins?.length !== 2 ||
      !Number.isSafeInteger(seal.minimum_off_ms) || seal.minimum_off_ms < 5000) throw Error('integrity');
  for (const [i, v] of power.banks.entries()) {
    if (v.slot !== i+1 || v.cmp_exit !== 0 || v.archive_sha256 !== seal.pins[i] ||
        !Number.isSafeInteger(v.off_ns) || v.off_ns < seal.minimum_off_ms * 1e6 ||
        !v.off_transfer_refused || v.power_on_status !== 0 || v.power_on_jedec !== 'EF 40 15')
      throw Error('integrity');
  }
}

export function showBanks(result, size, power, t) {
  $('dayPanel').classList.add('pair');
  $('versions').classList.add('two');
  $('historyTitle').textContent = t('两片同时断电 · 分别冷读','Shared outage · independent reads');
  $('firstFile').hidden = $('pairDoc').hidden = $('volumes').hidden = $('detach').hidden = false;
  $('bankFile').textContent = t('第 2 片（.gz）↓','Chip 02 (.gz) ↓');
  $('bankFile').download = '02.nor.gz';
  $('dayHint').textContent = t('按学习日切换，亮框标出所用芯片。','Choose a date to highlight its chip.');
  $('supply').textContent = t('两片同时断电','Both chips off');
  for (const [i, bank] of result.banks.entries()) {
    const chip = document.createElement('section');
    chip.className = 'volume';
    const title = document.createElement('header');
    const name = document.createElement('b'), usage = document.createElement('output');
    name.textContent = 'NOR 0' + bank.slot;
    usage.textContent = (100 * bank.used_bytes / size).toFixed(1) + '%';
    title.append(name,usage);
    const meter = document.createElement('progress');
    meter.max = size;
    meter.value = bank.used_bytes;
    meter.setAttribute('aria-label', name.textContent + t(' 已用容量',' occupied'));
    const label = document.createElement('small');
    const free = (size - bank.used_bytes).toLocaleString('en-US');
    label.textContent = t('剩余 ' + free + ' B',free + ' B free');
    chip.append(title,meter,label);
    $('volumes').append(chip);
    const v = power.banks[i], li = document.createElement('li'), value = document.createElement('span');
    value.textContent = (v.off_ns / 1e9).toFixed(9) + ' s · cmp ' + v.cmp_exit;
    li.append(name.textContent, value);
    $('versions').append(li);
  }
}

export function highlightBank(slot, seal, power, t) {
  const i = slot - 1;
  for (const group of [$('volumes'), $('versions')]) {
    [...group.children].forEach((el, n) => el.classList.toggle('active', n === i));
  }
  const v = power.banks[i];
  $('receiptTitle').textContent = 'NOR 0' + slot + t(' · 冷读凭据',' · Cold read');
  $('target').textContent = seal.pins[i];
  $('archive').textContent = v.archive_sha256;
  $('elapsed').textContent = (v.off_ns / 1e9).toFixed(9) + ' s';
  $('cmp').textContent = v.cmp_exit + t(' · 一致',' · Match');
}
