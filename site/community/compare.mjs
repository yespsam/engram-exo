// Compare two verified v1 runs, or a verified run with a local v1 preview.
export function compareChoices(first, second) {
  const fixed = first.model===second.model && first.seed===second.seed && first.training===second.training;
  if (!fixed) return {kind:'different-settings'};
  if (first.condition===second.condition) return {kind:'repeat'};

  let aToB=0, bToA=0;
  if(first.test.length!==second.test.length) throw Error('Trial count differs');
  first.test.forEach((row,index)=>{
    const other=second.test[index];
    if(row.draw!==other.draw || row.original!==other.original) throw Error('Unpaired trials');
    if(row.changed==='A' && other.changed==='B') aToB++;
    if(row.changed==='B' && other.changed==='A') bToA++;
  });
  return {kind:'paired', aToB, bToA, net:bToA-aToB};
}
