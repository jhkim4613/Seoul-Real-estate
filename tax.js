// 1세대 1주택 아파트의 보유세(재산세 + 종합부동산세) 계산. 금액 단위는 억 원.
// 2026년은 현행법, 2027년은 2026-12-02 국회를 통과한 종합부동산세법 개정 내용 기준.
// 2027년 재산세 특례(공정시장가액비율 43~45%, 9억 이하 특례세율)는 아직 확정 전이라 2026년과 같다고 본다.
const Tax = (() => {
  // 누진세: [구간 끝, 세율%]
  const step = (b, t) => { let s = 0, lo = 0; for (const [hi, r] of t) { if (b > lo) s += (Math.min(b, hi) - lo) * r / 100; lo = hi } return s };
  const STD = [[.6, .1], [1.5, .15], [3, .25], [Infinity, .4]], LOW = [[.6, .05], [1.5, .1], [3, .2], [Infinity, .35]];
  const RULE = {
    2026: { fair: .6, over: 12, live: 12, away: 12, half: 9, halfAway: 9, max: Infinity, rate: [[3, .5], [6, .7], [12, 1], [25, 1.3], [50, 1.5], [94, 2], [Infinity, 2.7]] },
    2027: { fair: .7, over: 14, live: 14, away: 12, half: 9, halfAway: 6, max: .08, rate: [[3, .5], [6, .7], [12, 1.3], [25, 1.5], [50, 2], [94, 2.7], [Infinity, 3.5]] }
  };
  RULE[2025] = RULE[2026];
  const fairP = p => p <= 3 ? .43 : p <= 6 ? .44 : .45;

  // 재산세. prevBase 가 있으면 과세표준상한(작년 과세표준 + 올해 과세표준의 5%)을 적용
  function property(p, prevBase) {
    const full = p * fairP(p), base = prevBase == null ? full : Math.min(full, prevBase + full * .05), tax = step(base, p <= 9 ? LOW : STD);
    return { base, full, tax, city: base * .0014, edu: tax * .2, total: tax * 1.2 + base * .0014, std: step(full, STD) };
  }
  // 세액공제율: 나이 + (보유 또는 거주), 합해서 80%까지
  const AGE = [0, .2, .3, .4], TERM = [0, .2, .4, .5];
  const credit = (y, o) => Math.min(.8, AGE[o.age] + (y < 2027 ? TERM[o.hold] : Math.max(TERM[o.hold] / 2, TERM[o.reside])));

  // 종부세(농어촌특별세 전). share: 한 사람의 지분
  function comp(y, p, o, pt, share, joint) {
    const R = RULE[y], mine = p * share, ded = joint ? (o.live ? R.half : R.halfAway) : o.live ? R.live : R.away;
    if (mine <= (joint ? 9 : R.over)) return { base: 0, ded, gross: 0, dup: 0, cut: 0, net: 0 };
    const base = (mine - ded) * R.fair, gross = step(base, R.rate);
    const dup = Math.min(gross, pt.tax * share * (base * fairP(p) * .004) / (pt.std * share));   // 재산세와 겹치는 몫
    const cut = joint ? 0 : Math.min((gross - dup) * credit(y, o), R.max);
    return { base, ded, gross, dup, cut, net: gross - dup - cut };
  }
  function oneWay(y, p, prev, o, pt, joint) {
    const share = joint ? .5 : 1, c = comp(y, p, o, pt, share, joint);
    // 세부담상한: 작년 재산세 + 종부세의 150%
    const q = property(prev), last = q.tax * share + comp(y - 1, prev, o, q, share, joint).net, lim = Math.max(0, last * 1.5 - pt.tax * share);
    const net = Math.min(c.net, lim);
    return { ...c, capped: net < c.net - 1e-9, before: c.net, net, farm: net * .2, total: net * 1.2 / share, joint };
  }
  // o: {joint, live, age 0~3, hold 0~3, reside 0~3}
  function year(y, p, prev, prevBase, o) {
    const pt = property(p, prevBase);
    let ct = oneWay(y, p, prev, o, pt, false);
    if (o.joint) { const j = oneWay(y, p, prev, o, pt, true); if (j.total <= ct.total) ct = j }   // 공동명의는 유리한 쪽
    return { pt, ct, total: pt.total + ct.total };
  }
  // p25, p26, p27: 공시가격
  function run(p25, p26, p27, o) {
    const a = year(2026, p26, p25, property(p25).full, o);
    return { 2026: a, 2027: year(2027, p27, p26, a.pt.base, o) };
  }
  return { run, property };
})();
if (typeof module !== 'undefined') module.exports = Tax;
