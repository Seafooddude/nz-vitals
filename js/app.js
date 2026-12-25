// NZ Vitals: loads data/data.json and renders tiles, question cards and
// trend charts (with hover tooltips). No libraries.
(function () {
  "use strict";

  // The site's own address. scripts/set_site_url.py rewrites this line, and every other copy of the
  // domain in the repo, when you move to a real domain.
  var SITE_URL = "https://nzvitals.org/";
  var SITE_HOST = SITE_URL.replace(/^https?:\/\//, "").replace(/\/$/, "");
  // indHref and rurl return root-relative paths ("/unemployment-rate") and SITE_URL ends in a slash,
  // so the two cannot simply be concatenated without doubling it.
  function absUrl(path) { return SITE_URL.replace(/\/$/, "") + path; }

  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  // Display settings per indicator. Add an entry here when you add an indicator.
  var CFG = {
    cpi: { growth: true, label: "CPI inflation", suffix: "y/y", change: "year", changeNote: "vs a year ago",
           band: [1, 3], ref: 2, refLabel: "RBNZ target 1–3%",
           tip: "Annual change in the Consumers Price Index, the main measure of inflation in New Zealand." },
    unemployment: { label: "Unemployment", change: "year", changeNote: "vs a year ago",
           tip: "Share of the labour force without a job and actively looking for one." },
    ocr: { label: "Official Cash Rate", dp: 2, bp: true, change: "year", changeNote: "vs a year ago", step: true,
           tip: "The Reserve Bank's policy interest rate. It sets the tone for mortgage and savings rates." },
    gdp: { label: "Real GDP", suffix: "q/q", change: "year", changeNote: "vs a year ago", growth: true, sayWas: true,
           tip: "Quarterly growth in production GDP, Stats NZ's official measure: the volume of goods and services produced in New Zealand, adjusted for inflation and seasonal patterns." },
    gdp_annual: { label: "Real GDP (annual average)", suffix: "annual avg", change: "year", changeNote: "vs a year ago", growth: true,
           tip: "Growth in production GDP over the latest four quarters compared with the four quarters before. This is the annual-average growth rate Stats NZ reports." },
    // The authors' two charts keep their own palette and line weights, so they read the same here as in the R originals.
    output_gap: { label: "Output gap", change: "year", changeNote: "vs a year ago", ref: 0, refLabel: "Output at potential",
           palette: "authors", legend: "Unemployment-augmented output gap", legendB: "GDP only output gap", clip: [-4, 4],
           tip: "How far GDP is above (positive) or below (negative) its estimated potential, as a % of potential. The authors' estimate, blended with an unemployment-based measure at the recent end." },
    potential_growth: { label: "Potential growth", suffix: "annual avg", change: "year", changeNote: "vs a year ago", growth: true, bars: true, palette: "authors",
           tip: "Estimated annual-average growth in the economy's capacity to produce, for complete calendar years. The authors' estimate (Beveridge-Nelson decomposition of GDP)." },
    underutilisation: { label: "Underutilisation", change: "year", changeNote: "vs a year ago",
           tip: "The share of the extended labour force that is unemployed, underemployed or available to work but not looking. It is a broader measure of spare labour capacity than unemployment." },
    neet: { label: "Young people not in work or study", change: "year", changeNote: "vs a year ago",
           tip: "The share of 15 to 24 year olds not in employment, education or training (the NEET rate), from the Household Labour Force Survey." },
    core_cpi: { label: "Core inflation", suffix: "y/y", change: "year", changeNote: "vs a year ago", growth: true, band: [1, 3], bandLabel: "Reserve Bank target 1–3%",
           tip: "The Reserve Bank's sectoral factor model estimate of underlying inflation: the common trend across the CPI basket, using every price component. It is one of the measures the Reserve Bank watches." },
    food_cpi: { label: "Food prices", suffix: "y/y", change: "year", changeNote: "vs a year ago", growth: true,
           tip: "Annual inflation in the CPI food group. Food is about a fifth of household spending and moves faster than the rest of the basket, so it shapes how inflation feels." },
    gdp_per_capita: { label: "Real GDP per person", suffix: "y/y", change: "year", changeNote: "vs a year ago", growth: true,
           tip: "Annual growth in real GDP divided by the resident population. Total output can keep rising on population growth alone while output per person falls." },
    wages_private: { label: "Average hourly earnings", suffix: "y/y", change: "year", changeNote: "vs a year ago", growth: true, legend: "Private sector",
           tip: "Annual growth in average hourly earnings from the Quarterly Employment Survey: what people are actually paid, including changes in the mix of jobs. The labour cost index shown alongside it instead holds the quantity and quality of labour input fixed." },
    real_wages: { label: "Real wage growth", suffix: "y/y", change: "year", changeNote: "vs a year ago", growth: true,
           tip: "Annual growth in pay rates (the labour cost index) after CPI inflation, worked out by NZ Vitals. Below zero means prices rose faster than pay rates." },
    exports_vol: { label: "Export volumes", suffix: "y/y", change: "year", changeNote: "vs a year ago", growth: true,
           tip: "Annual change in the volume of goods and services exported, adjusted for prices." },
    imports_vol: { label: "Import volumes", suffix: "y/y", change: "year", changeNote: "vs a year ago", growth: true,
           tip: "Annual change in the volume of goods and services imported, adjusted for prices." },
    gne: { label: "Real domestic demand", suffix: "y/y", change: "year", changeNote: "vs a year ago", growth: true,
           tip: "Annual growth in real gross national expenditure: everything spent in New Zealand on consumption and investment, before trade with the rest of the world." },
    tradables: { label: "Tradables", suffix: "y/y", change: "year", changeNote: "vs a year ago", growth: true,
           tip: "Annual inflation in goods and services that are traded internationally (petrol, cars, appliances, imported food). It follows the NZ dollar and world prices more than domestic demand." },
    retail_sales: { label: "Retail sales (value)", change: "year", changeNote: "vs a year ago",
           tip: "What households spent in shops each quarter, in dollars, seasonally adjusted. It includes price rises." },
    retail_volume: { label: "Retail sales (volume)", change: "year", changeNote: "vs a year ago",
           tip: "The quantity bought in shops each quarter after removing price changes, seasonally adjusted." },
    spend_c: { label: "Household spending", change: "year", changeNote: "vs a year ago",
           tip: "What households spend, as a share of GDP. It is the largest part of the economy." },
    spend_i: { label: "Investment", change: "year", changeNote: "vs a year ago",
           tip: "Spending on housing, buildings, machinery and stock, as a share of GDP." },
    spend_g: { label: "Government consumption", change: "year", changeNote: "vs a year ago",
           tip: "Government's own spending on goods and services (not transfers like benefits), as a share of GDP." },
    spend_nx: { label: "Net exports & discrepancy", change: "year", changeNote: "vs a year ago",
           tip: "Exports minus imports, as a share of GDP. It is worked out as what is left of GDP after the other spending parts, so it also includes the statistical discrepancy. Negative means New Zealand bought more from the world than it sold." },
    consents_q: { label: "Building consents", suffix: "dwellings, qtr", change: "year", changeNote: "vs a year ago",
           tip: "Consents issued for new homes each quarter, seasonally adjusted. An early signal of home building." },
    migration: { label: "Net migration", suffix: "people, year", change: "year", changeNote: "vs a year ago",
           tip: "Net migration over the latest 12 months: arrivals of long-term migrants minus departures. A rolling year, because the monthly figures are strongly seasonal. The most recent months are provisional and are usually revised up." },
    gini: { label: "Income inequality", change: "year", changeNote: "vs a year ago",
           tip: "The Gini coefficient of household disposable income: 0 means everyone has the same income, 1 means one household has it all. A lower number is a more equal distribution." },
    participation: { label: "Participation rate", change: "year", changeNote: "vs a year ago",
           tip: "Share of working-age people who are employed or looking for work, seasonally adjusted. A high rate means more of the population is in the labour market." },
    employment: { growth: true, label: "Employment growth", suffix: "y/y", change: "year", changeNote: "vs a year ago",
           tip: "Annual change in the number of people employed, from the Household Labour Force Survey." },
    wages: { growth: true, label: "Wage growth", suffix: "y/y", change: "year", changeNote: "vs a year ago",
           tip: "The labour cost index measures changes in salary and wage rates for a fixed quantity and quality of labour input. This is its annual growth rate." },
    nontradables: { growth: true, label: "Non-tradables", suffix: "y/y", change: "year", changeNote: "vs a year ago",
           tip: "Annual inflation in goods and services not traded internationally (rents, rates, insurance, services). It reflects domestic demand and domestic demand is a key channel through which the Reserve Bank can use monetary policy to achieve its inflation goals." },
    houses: { growth: true, label: "House prices", suffix: "y/y", change: "year", changeNote: "vs a year ago",
           tip: "Annual change in house prices. Housing is a big part of household wealth and spending in New Zealand." },
    current_account: { label: "Current account", suffix: "NZ$bn", change: "year", changeNote: "vs a year ago",
           tip: "Quarterly balance of New Zealand's trade, investment income and transfers with the world, in NZ$ billion. A deficit means the country is borrowing from abroad to fund spending." },
    consumer_conf: { label: "Consumer confidence (OECD)", suffix: "100 = neutral", change: "year", changeNote: "vs a year ago", ref: 100, refLabel: "Long-run average",
           tip: "OECD composite index of how households feel about the economy and their finances. 100 is the long-run average; above 100 is more upbeat than usual." },
    region_rel: { ref: 100, refLabel: "New Zealand = 100" },
    business_conf: { label: "Business confidence (OECD)", suffix: "100 = neutral", change: "year", changeNote: "vs a year ago", ref: 100, refLabel: "Long-run average",
           tip: "OECD composite index of firms' views on output, orders and the outlook. 100 is the long-run average; above 100 is more upbeat than usual." },
    bond10: { label: "10-year govt bond", dp: 2, bp: true, change: "year", changeNote: "vs a year ago",
           tip: "The interest rate the government pays to borrow for 10 years. It anchors long-term fixed mortgage rates." },
    twi: { label: "NZ dollar (TWI)", change: "year", changeNote: "vs a year ago",
           tip: "Trade-weighted index: the NZ dollar against a basket of our main trading partners' currencies." },
    mortgage: { label: "Mortgage rate", change: "year", changeNote: "vs a year ago", dp: 2, bp: true,
                legend: "Two-year fixed", legendB: "Floating",
                tip: "The average advertised two-year fixed mortgage rate, with the floating rate alongside. This is the rate households actually pay, as against the OCR the Reserve Bank sets." },
    productivity: { label: "Labour productivity", change: "year", changeNote: "vs the year before",
                    tip: "Output per hour worked in the measured sector, annual % change. The long-run driver of wages and living standards." },
    terms_of_trade: { label: "Terms of trade", change: "year", changeNote: "vs a year ago", dp: 0,
                      suffix: "June 2002 = 1000",
                      tip: "Export prices against import prices. Above 1000, New Zealand is getting more for what it sells than it did in mid-2002." }
  };

  // Each question card leads with an answer worked out from the data, then the numbers behind it.
  // `answer(by)` returns {verdict, detail}; the rule it applies is spelled out in the card's note so a reader can
  // disagree with it on the evidence rather than having to guess what it means.
  // The point a year before the latest one, for a whole indicator. yearAgo() below does the work on the series.
  function yearAgoOf(ind) {
    var s = ind && ind.series;
    return (!s || s.length < 2) ? null : yearAgo(s);
  }
  function pp(x) { return Number(Math.abs(x).toFixed(1)) + " pp"; }

  // The four question cards. rows: [label, indicator id, metric].
  var QUESTIONS = [
    { title: "Is inflation back within the target band?", link: "cpi",
      rows: [["Annual CPI inflation", "cpi", "latest"], ["Change from previous quarter", "cpi", "delta"]],
      answer: function (by) {
        var ind = by.cpi;
        if (!ind || ind.placeholder) return null;
        var v = latest(ind).value, when = whenText(latest(ind));
        if (v >= 1 && v <= 3) return { verdict: "Yes", detail: "Inflation was " + fmt(v, "%") + " " + when + ", inside the 1–3% band." };
        var above = v > 3;
        return { verdict: "No", detail: "Inflation was " + fmt(v, "%") + " " + when + ", " + pp(above ? v - 3 : 1 - v) +
          (above ? " above the top" : " below the bottom") + " of the band." };
      },
      note: "The Reserve Bank aims to keep annual CPI inflation between 1% and 3%, close to 2% over the medium term." },
    { title: "Is the labour market weakening?", link: "unemployment",
      rows: [["Unemployment rate", "unemployment", "latest"], ["Change on a year ago", "unemployment", "yoy"], ["Change from previous quarter", "unemployment", "delta"]],
      answer: function (by) {
        var ind = by.unemployment;
        if (!ind || ind.placeholder) return null;
        var prev = yearAgoOf(ind);
        if (!prev) return null;
        var now = latest(ind), diff = now.value - prev.value;
        var jobs = by.employment && !by.employment.placeholder
          ? " Employment was " + (latest(by.employment).value >= 0 ? "up " : "down ") + fmtI(Math.abs(latest(by.employment).value), by.employment) + " on a year earlier." : "";
        var head = "Unemployment was " + fmt(now.value, "%") + " " + whenText(now) + ", ";
        if (diff >= 0.3) return { verdict: "Yes", detail: head + "up " + pp(diff) + " on a year ago." + jobs };
        if (diff <= -0.3) return { verdict: "No", detail: head + "down " + pp(diff) + " on a year ago." + jobs };
        return { verdict: "Broadly steady", detail: head + "little changed on a year ago." + jobs };
      },
      note: "A rising unemployment rate is one of the clearest signs that hiring is cooling. This card reads a rise of at least 0.3 points over a year as weakening, and a fall of at least 0.3 points as tightening." },
    { title: "Is monetary policy tightening or easing?", link: "ocr",
      rows: [["Official Cash Rate", "ocr", "latest"], ["Change on a year ago", "ocr", "yoybp"], ["Last change", "ocr", "lastchange"]],
      answer: function (by) {
        var ind = by.ocr;
        if (!ind || ind.placeholder) return null;
        var prev = yearAgoOf(ind);
        if (!prev) return null;
        var now = latest(ind), bp = Math.round((now.value - prev.value) * 100);
        var move = rateMove(ind);
        var head = "The OCR is " + (move ? moveText(ind, move) : fmtI(now.value, ind)) + ". ";
        if (bp > 0) return { verdict: "Tightening", detail: head + "It is " + bp + " basis points higher than a year ago." };
        if (bp < 0) return { verdict: "Easing", detail: head + "It is " + Math.abs(bp) + " basis points lower than a year ago." };
        return { verdict: "On hold", detail: head + "It is at the same level as a year ago." };
      },
      note: "Raising the OCR makes borrowing dearer and cools spending and inflation. Cutting it does the opposite. This card compares the OCR with its level a year ago." },
    { title: "What is the NZ dollar doing?", link: "twi",
      rows: [["NZ dollar (TWI)", "twi", "latest"], ["Change on a year ago", "twi", "yoy"], ["12-month range (month-ends)", "twi", "range"]],
      answer: function (by) {
        var ind = by.twi;
        if (!ind || ind.placeholder) return null;
        var prev = yearAgoOf(ind);
        if (!prev) return null;
        var now = latest(ind), pct = (now.value / prev.value - 1) * 100;
        var head = "The TWI is " + fmt(now.value, "index") + ", ";
        var move = Number(Math.abs(pct).toFixed(1)) + "% " + (pct > 0 ? "above" : "below") + " its level a year ago.";
        if (pct >= 2) return { verdict: "Rising", detail: head + move + " A stronger dollar holds imported prices down." };
        if (pct <= -2) return { verdict: "Falling", detail: head + move + " A weaker dollar makes imports dearer." };
        return { verdict: "Broadly flat", detail: head + "within 2% of its level a year ago." };
      },
      note: "The TWI measures the NZ dollar against a basket of trading partners' currencies. A weaker NZ dollar makes imports dearer and tends to lift inflation. A stronger one does the opposite. This card counts a move of 2% or more over a year as rising or falling." }
  ];

  // Plain-English notes for each indicator's own page.
  // Plain-English notes for each indicator's own page, loaded from data/notes.json so that the nightly job can write
  // the same words into the pre-rendered pages (scripts/prerender.py). Charts still draw if the file is missing.
  var NOTES = {};
  function loadNotes() {
    return fetch("data/notes.json", { cache: "no-cache" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { if (j) Object.keys(j).forEach(function (k) { if (!NOTES[k] && Array.isArray(j[k])) NOTES[k] = j[k]; }); })
      .catch(function () { });
  }

  // The Key Indicators tiles, in reading order: economy and prices on the first row, rates and sentiment on the second.
  var KEY_TILES = ["gdp", "unemployment", "wages", "cpi", "nontradables", "houses",
                   "ocr", "migration", "consents_q", "current_account", "consumer_conf", "business_conf"];

  // Trend charts are shown in these groups, in this order. Indicators not listed land in "More".
  // Where a Trends group has a topic page of its own, the group heading links to it.
  var GROUP_TOPIC = {
    growth: ["new-zealand-economic-growth", "Economic growth in New Zealand"],
    spending: ["new-zealand-spending-and-confidence", "Spending and confidence in New Zealand"],
    prices: ["new-zealand-inflation", "Inflation in New Zealand"],
    housing: ["new-zealand-housing", "Housing in New Zealand"],
    confidence: ["new-zealand-spending-and-confidence", "Spending and confidence in New Zealand"],
    rates: ["new-zealand-interest-rates", "Interest rates in New Zealand"],
    dollar: ["the-new-zealand-dollar-and-trade", "The New Zealand dollar and trade"]
  };

  var GROUPS = [
    { id: "growth", title: "Growth and jobs", ids: ["gdp", "gdp_annual", "gdp_per_capita", "productivity", "unemployment", "participation", "employment", "wages", "real_wages", "wages_private", "underutilisation", "neet", "migration"] },
    { id: "spending", title: "Spending and trade", ids: ["retail_sales", "retail_volume", "gne", "exports_vol", "imports_vol", "spend_c", "spend_i", "spend_g", "spend_nx"] },
    { id: "prices", title: "Prices", ids: ["cpi", "core_cpi", "nontradables", "tradables", "food_cpi", "houses"] },
    { id: "housing", title: "Housing", ids: ["consents_q", "m_rent", "m_consents", "m_dwellings", "m_rent_aff", "m_mort_aff", "m_dep_aff"] },
    { id: "households", title: "Households", ids: ["gini", "m_income_median", "m_income_mean", "m_cp_bhc", "m_cp_ahc", "m_cp_hardship", "m_cp_severe"] },
    { id: "communities", title: "Crime and education", ids: ["m_crime_total", "m_crime_burglary", "m_crime_vehicle", "m_crime_assault", "m_leavers_l2", "m_leavers_l3"] },
    { id: "confidence", title: "Confidence", ids: ["consumer_conf", "business_conf"] },
    { id: "rates", title: "Interest rates and markets", ids: ["ocr", "mortgage", "bond10"] },
    { id: "dollar", title: "The NZ dollar and trade", ids: ["twi", "terms_of_trade", "current_account"] }
  ];

  // Chart time range (years back from the newest point; 0 = everything we hold).
  var rangeYears = 10;  // charts open on the last ten years, so comparisons are not anchored on a Covid quarter; the buttons widen or narrow it
  var charts = [];

  // Indicators the site no longer carries. An older data.json can still hold them until the next daily update drops them.
  var RETIRED = { gdt: 1, nzx50: 1, nzdusd: 1 };
  function retire(data) {
    if (data && data.indicators) data.indicators = data.indicators.filter(function (i) { return !RETIRED[i.id]; });
    if (data) data.placeholder = (data.indicators || []).some(function (i) { return i.placeholder; });
    // The nightly job stamps each indicator with the slug of its pre-rendered page, so links point at the real URL.
    if (data && data.indicators) data.indicators.forEach(function (i) { if (i.slug) SLUGS[i.id] = i.slug; });
    return data;
  }

  // The canonical address of an indicator's page. The nightly job gives each indicator a slug and pre-renders
  // <slug>.html; indicator.html?id= still works for links shared before that, and points here with rel=canonical.
  var SLUGS = {};
  // How unusual is the latest reading, against this series' own record? Econvitals scores its composites this way
  // and it is the one thing a single number on a tile cannot tell you: whether 3% is a lot. Standard deviations
  // from the series' own mean, over the ten years to the latest reading where there is that much history, so a
  // long series is judged against the recent regime rather than against the 1960s.
  function unusual(ind, years) {
    var s = (ind.series || []).filter(function (p) { return !p.synthetic && typeof p.value === "number"; });
    if (s.length < 12) return null;
    var endT = new Date(s[s.length - 1].date).getTime();
    var cut = endT - (years || 10) * 31557600000;
    var w = s.filter(function (p) { return new Date(p.date).getTime() >= cut; });
    if (w.length < 12) w = s;
    var n = w.length, sum = 0, k;
    for (k = 0; k < n; k++) sum += w[k].value;
    var mean = sum / n, sq = 0;
    for (k = 0; k < n; k++) sq += (w[k].value - mean) * (w[k].value - mean);
    var sd = Math.sqrt(sq / (n - 1));
    if (!sd || !isFinite(sd)) return null;
    var z = (s[s.length - 1].value - mean) / sd, a = Math.abs(z);
    var how = a < 0.5 ? "about usual" : a < 1 ? (z > 0 ? "a little above usual" : "a little below usual")
      : a < 1.75 ? (z > 0 ? "well above usual" : "well below usual")
      : (z > 0 ? "far above usual" : "far below usual");
    var first = w[0], span = Math.round((endT - new Date(first.date).getTime()) / 31557600000);
    return { z: z, how: how, mean: mean, n: n, since: first, years: span };
  }

  // Most of what the site shows is an official series republished. Two things are not: the output gap and
  // potential growth are the authors' own estimates. Saying so plainly is both honest and the strongest claim
  // this site has - nobody else publishes them for New Zealand.
  var OWN_WORK = { output_gap: 1, potential_growth: 1 };
  // Each source sets its own terms; scripts/prerender.py works out which apply and writes them into data.json.
  function termsHtml(ind) {
    return ind.licence && ind.licence_url ? ' · Terms: <a href="' + esc(ind.licence_url) + '">' + esc(ind.licence) + "</a>" : "";
  }
  function ownTag(id) { return OWN_WORK[id] ? ' <span class="tag own">Authors\u2019 estimate</span>' : ""; }

  // Cloudflare Pages serves the extensionless form and 308-redirects the .html form to it, so every URL
  // the site published was a redirect. The query-string fallback goes the same way: Pages resolves
  // /indicator from indicator.html and the query rides along untouched. The page stays noindex, since
  // one file serves every indicator; this is only so a link a reader follows is not a redirect.
  function indHref(id) { return SLUGS[id] ? "/" + SLUGS[id] : "/indicator?id=" + encodeURIComponent(id); }

  var $ = function (id) { return document.getElementById(id); };

  // "Back to top" button on long pages.
  document.addEventListener("DOMContentLoaded", function () {
    var b = document.createElement("button");
    b.type = "button"; b.className = "totop"; b.hidden = true; b.setAttribute("aria-label", "Back to top"); b.textContent = "↑";
    b.addEventListener("click", function () { window.scrollTo({ top: 0 }); var m = document.getElementById("main"); if (m) { m.setAttribute("tabindex", "-1"); m.focus({ preventScroll: true }); } });
    document.body.appendChild(b);
    var onScroll = function () { b.hidden = window.scrollY < 900; };
    window.addEventListener("scroll", onScroll, { passive: true });
  });

  // ---- The authors' at-risk figures (data/at_risk.json) ---------------------------------
  // Michael Ryan's quantile models write their probabilities to a table in his own repository; the nightly job
  // copies it here. Drawn rather than embedded as a picture, so the figures carry the site's type, the same
  // palette as the output gap, and the save and copy buttons every other chart has.
  // Two series told apart by hue alone fails 1.4.1 on its own terms, and the particular pair here fails in
  // practice too: --blue and --red are 1.21:1 in luminance, so in greyscale they collapse to the same grey.
  // briefing.html is built to be printed and this audience prints on office mono printers. The hatch rides
  // on top of whatever fill the stylesheet gives the bar, so it stays correct if the palette changes.
  var riskSeq = 0;

  // A probability that is above zero is not "0%".
  function riskPct(v) { return v > 0 && Math.round(v) === 0 ? "under 1%" : Math.round(v) + "%"; }

  // The quarter a horizon lands on, counted from the model's origin ("2026Q3" plus 4 is "2027 Q3").
  function quarterAfter(origin, horizon) {
    var m = /^(\d{4})Q([1-4])$/.exec(String(origin || ""));
    if (!m) return null;
    var n = m[1] * 4 + (m[2] - 1) + horizon;
    return Math.floor(n / 4) + " Q" + (n % 4 + 1);
  }

  // Drawn at the width of its card, as the other charts are, so the text stays 12px on a phone or a projector
  // instead of shrinking with the drawing.
  function riskPanel(groups, series, opts, width, hatchId) {
    var W = Math.max(width, 240), H = 300, L = 40, R = 6, T = 30, B = 34;
    var plotW = W - L - R, plotH = H - T - B;
    var max = opts.max || 100;
    var gw = plotW / groups.length;
    var bw = Math.min(58, (gw - 8) / series.length);
    var svg = [], g, i, k;

    for (k = 0; k <= 4; k++) {           // gridlines every quarter of the scale
      var gy = T + plotH - (plotH * k / 4);
      svg.push('<line class="grid" x1="' + L + '" y1="' + gy.toFixed(1) + '" x2="' + (W - R) + '" y2="' + gy.toFixed(1) + '"/>');
      svg.push('<text class="ax" x="' + (L - 7) + '" y="' + (gy + 4).toFixed(1) + '" text-anchor="end">' + (max * k / 4) + '%</text>');
    }
    for (i = 0; i < groups.length; i++) {
      g = groups[i];
      var cx = L + gw * i + gw / 2;
      for (k = 0; k < series.length; k++) {
        var v = g.values[k];
        if (typeof v !== "number") continue;
        var h = Math.max(1, plotH * (v / max));
        var x = cx - (series.length * bw) / 2 + k * bw + 2;
        var y = T + plotH - h;
        svg.push('<rect class="rb rb' + k + '" x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" width="' +
          (bw - 4).toFixed(1) + '" height="' + h.toFixed(1) + '"/>');
        if (k === 1) svg.push('<rect class="rbh" x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" width="' +
          (bw - 4).toFixed(1) + '" height="' + h.toFixed(1) + '" fill="url(#' + hatchId + ')"/>');
        // "under 1%" is wider than a narrow bar and would run into its neighbour, so there it takes two lines.
        var mid = (x + (bw - 4) / 2).toFixed(1), label = riskPct(v).split(" ");
        if (label.length > 1 && bw >= 64) label = [label.join(" ")];
        label.forEach(function (part, n) {
          svg.push('<text class="rbv" style="font-size:12px" x="' + mid + '" y="' + (y - 7 - (label.length - 1 - n) * 13).toFixed(1) +
            '" text-anchor="middle">' + part + "</text>");
        });
      }
      svg.push('<text class="ax" x="' + cx.toFixed(1) + '" y="' + (T + plotH + 20) + '" text-anchor="middle">' + esc(g.label) + "</text>");
    }
    svg.push('<line class="axis" x1="' + L + '" y1="' + (T + plotH) + '" x2="' + (W - R) + '" y2="' + (T + plotH) + '"/>');

    var key = series.length > 1 ? '<p class="rkey">' + series.map(function (nm, j) {
      return '<span class="rkeyi"><span class="rsw rsw' + j + '"></span>' + esc(nm) + "</span>";
    }).join("") + "</p>" : "";

    var defs = series.length > 1 ? '<defs><pattern id="' + hatchId + '" width="7" height="7" ' +
      'patternUnits="userSpaceOnUse" patternTransform="rotate(45)">' +
      '<line x1="0" y1="0" x2="0" y2="7" stroke="#fff" stroke-width="2.5" stroke-opacity="0.75"/>' +
      "</pattern></defs>" : "";

    return '<figure class="riskfig' + (opts.panelClass ? " risk-" + opts.panelClass : "") + '"><svg class="riskchart" viewBox="0 0 ' + W + " " + H +
      '" width="' + W + '" height="' + H + '" role="img" aria-label="' + esc(opts.alt) + '" preserveAspectRatio="xMidYMid meet">' + defs +
      svg.join("") + "</svg>" + key +
      (opts.caption ? "<figcaption>" + esc(opts.caption) + "</figcaption>" : "") + "</figure>";
  }

  // Redrawn whenever the card changes width, like mountChart.
  function mountRisk(host, groups, series, opts) {
    var hatchId = "rhatch" + (++riskSeq), lastW = 0;
    function render() {
      var w = host.clientWidth;
      if (!w || w === lastW) return;
      lastW = w;
      host.innerHTML = riskPanel(groups, series, opts, w, hatchId);
    }
    if (window.ResizeObserver) new ResizeObserver(render).observe(host);
    else window.addEventListener("resize", render);
    render();
  }

  // Each at-risk figure is presented exactly as the output gap beside it: a card with a title, the authors'
  // badge, a sentence saying what the latest reading is, a source line, and the same save and copy buttons.
  // It is the same kind of claim by the same people, so it should not look like a different kind of thing.
  function riskCard(grid, opts) {
    var el = document.createElement("article");
    var lvl = opts.level || 2;
    el.className = "card";
    el.id = "risk-" + opts.id;
    el.innerHTML =
      "<h" + lvl + ">" + esc(opts.title) + ' <span class="tag">' + esc(opts.frequency || "Quarterly") + "</span>" +
        ' <span class="tag own">Authors\u2019 estimate</span></h' + lvl + ">" +
      '<div class="chart-host riskhost" data-h="300"></div>' +
      '<p class="summary">' + esc(opts.summary) + "</p>" +
      '<p class="source">Source: <a href="https://github.com/mjryan242/NZvitals">authors\u2019 calculation</a> \u00b7 ' +
        esc(opts.when) + ' \u00b7 <a href="/about#at-risk">How it is estimated</a></p>';
    chartTools(el.querySelector(".chart-host"), { id: opts.id, name: opts.title, source: opts.source,
      summary: opts.summary, key: opts.series, vintage: opts.vintage }, opts.source);
    grid.appendChild(el);   // on the page first: the chart is drawn at the width it finds
    mountRisk(el.querySelector(".chart-host"), opts.groups, opts.series, opts.chart);
  }

  // A saved picture travels without the page, so it says which run of the model it shows.
  function riskVintage(d, origin) {
    return "Forecast origin " + (origin || "") + "." +
      (ISO_DAY.test(String(d.updated || "")) ? " Model estimated on data to " + isoToText(d.updated) + "." : "");
  }

  function renderAtRisk(d) {
    var grid = $("atrisk-grid");
    if (!grid || !d) return;
    vintageLine(d);
    grid.innerHTML = "";
    var pct = riskPct;

    if (d.inflation && d.inflation.items && d.inflation.items.length) {
      // "Next quarter" goes stale as the months pass, so each group is named for the quarter it forecasts.
      var when = function (it) { return quarterAfter(d.inflation.origin, it.horizon) || String(it.quarter).replace("Q", " Q"); };
      var gs = d.inflation.items.map(function (it) { return { label: when(it), values: [it.below, it.above] }; });
      var first = d.inflation.items[0], last = d.inflation.items[d.inflation.items.length - 1];
      riskCard(grid, {
        id: "inflation",
        level: 3,
        title: "Inflation-at-Risk",
        summary: "The chance annual CPI inflation sits above 3% is " + pct(first.above) + " in " +
          when(first) + ", and " + pct(last.above) + " in " + when(last) +
          ". The chance it falls below 1% in " + when(last) + " is " + pct(last.below) + ".",
        when: "Forecast origin " + (d.inflation.origin || ""),
        vintage: riskVintage(d, d.inflation.origin),
        source: "Authors' calculation, after Adrian, Boyarchenko and Giannone (2019)",
        groups: gs,
        series: ["Below 1% (too cold)", "Above 3% (too hot)"],
        chart: { max: 100, alt: "Probability that annual CPI inflation falls outside the 1 to 3 percent band. " +
          d.inflation.items.map(function (r) { return when(r) + ": below 1% " + pct(r.below) + ", above 3% " + pct(r.above); }).join("; ") + "." }
      });
    }

    (d.fiscal && d.fiscal.groups ? d.fiscal.groups : []).forEach(function (grp, gi) {
      var gs = grp.items.map(function (it) { return { label: String(it.year), values: [it.prob] }; });
      var a = grp.items[0], b = grp.items[grp.items.length - 1];
      var short = grp.model === "debt" ? "net debt stays below 40% of GDP" : "the operating balance is back in surplus";
      riskCard(grid, {
        id: grp.model,
        level: 3,
        title: grp.model === "debt" ? "Debt-at-Risk" : "Deficit-at-Risk",
        frequency: "Annual",
        summary: "The chance " + short + " is " + pct(a.prob) + " in " + a.year + ", rising to " +
          pct(b.prob) + " by " + b.year + "." +
          (typeof b.median === "number" ? " The median path has it at " + (b.median < 0 ? "\u2212" : "") +
            Math.abs(b.median).toFixed(1) + "% of GDP in " + b.year + "." : ""),
        when: "Forecast origin " + (d.fiscal.origin || ""),
        vintage: riskVintage(d, d.fiscal.origin),
        source: "Authors' calculation, after Adrian, Boyarchenko and Giannone (2019)",
        groups: gs,
        series: [grp.label],
        chart: { max: 100, panelClass: grp.model,
          alt: grp.label + " by forecast year: " + grp.items.map(function (r) { return r.year + " " + pct(r.prob); }).join("; ") + "." }
      });
    });

    var it = $("inflation-risk-table");
    if (it && d.inflation && d.inflation.items) {
      var n2 = { 1: "1 quarter ahead", 4: "4 quarters ahead", 8: "8 quarters ahead" };
      it.innerHTML = '<div class="tablewrap"><table class="dtable"><caption class="shown">Probability annual CPI inflation is outside the 1 to 3 percent band</caption>' +
        '<thead><tr><th scope="col">Horizon</th><th scope="col">Quarter</th><th scope="col">Below 1%</th><th scope="col">Above 3%</th></tr></thead><tbody>' +
        d.inflation.items.map(function (r) {
          return '<tr><th scope="row">' + esc(n2[r.horizon] || r.horizon + " quarters") + "</th><td>" +
            esc(r.quarter) + "</td><td>" + r.below.toFixed(1) + "%</td><td>" + r.above.toFixed(1) + "%</td></tr>";
        }).join("") + "</tbody></table></div>";
    }
    var ft = $("fiscal-risk-table");
    if (ft && d.fiscal && d.fiscal.groups) {
      ft.innerHTML = d.fiscal.groups.map(function (grp) {
        return '<div class="tablewrap"><table class="dtable"><caption class="shown">' + esc(grp.label) + "</caption>" +
          '<thead><tr><th scope="col">Forecast year</th><th scope="col">' + esc(grp.label) + '</th><th scope="col">Median ' + esc(grp.unit || "") + "</th></tr></thead><tbody>" +
          grp.items.map(function (r) {
            return '<tr><th scope="row">' + r.year + "</th><td>" + r.prob.toFixed(1) + "%</td><td>" +
              (typeof r.median === "number" ? r.median.toFixed(1) : "\u2013") + "</td></tr>";
          }).join("") + "</tbody></table></div>";
      }).join("");
    }
    markScrollers();
  }

  // How fast is it moving now, against how fast it moved over the year? In a turning point those differ, because
  // the annual figure is still carrying quarters that are months out of date. Shown only where the site holds the
  // underlying index and the nightly job could work it out.
  function paceHtml(ind) {
    var p = ind.pace;
    if (!p) return "";
    function cell(v) {
      return '<td class="' + (v > 0 ? "up" : v < 0 ? "down" : "") + '">' +
        esc((v > 0 ? "+" : v < 0 ? "\u2212" : "") + Math.abs(v).toFixed(1) + "%") + "</td>";
    }
    return '<section id="pace"><h2 class="section-title">Recent pace</h2>' +
      '<p class="hint">The same series over three windows, each as an annual rate. When the latest quarter runs well ' +
      "above or below the year, the annual figure is lagging a turn. Through " + esc(p.label) + ".</p>" +
      '<div class="tablewrap"><table class="dtable"><caption class="sr-only">Growth over three windows, annualised</caption>' +
      "<thead><tr><th scope=\"col\">Latest quarter</th><th scope=\"col\">Two quarters</th><th scope=\"col\">Year</th></tr></thead>" +
      "<tbody><tr>" + cell(p.quarter) + cell(p.two) + cell(p.year) + "</tr></tbody></table></div></section>";
  }

  // A ready-made reference. Academics will cite a page that tells them how; most will not stop to work it out,
  // and a site that is cited properly is a site that gets found.
  function citeHtml(ind, data) {
    var when = (data && data.updated || "").slice(0, 10);
    var year = when ? when.slice(0, 4) : String(new Date().getFullYear());
    var url = absUrl(indHref(ind.id));
    // The reader's own date: "retrieved" means the day they looked, not the day the figures last changed.
    var now = new Date(), read = now.getDate() + " " + MON[now.getMonth()] + " " + now.getFullYear();
    var text = "Cameron, M., Ryan, M., & Dunseath, T. (" + year + "). " + ind.name + ". NZ Vitals." +
      (ind.source ? " Data: " + ind.source + "." : "") + " Retrieved " + read + ", from " + url;
    return '<details class="datasec cite"><summary>Cite this page</summary>' +
      '<p class="citetext" id="citetext">' + esc(text) + "</p>" +
      '<div class="data-actions"><button type="button" class="btn" id="citecopy">Copy citation</button></div>' +
      '<p class="hint">Figures are revised, so the date you retrieved them is part of the reference.</p></details>';
  }

  // ---- Revisions (data/revisions.json) --------------------------------------------------
  // Written by the nightly job when a figure that was already published comes back with a different value.
  var REV = null;
  function loadRevisions() {
    return fetch("data/revisions.json").then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; }).then(function (d) { REV = d; return d; });
  }

  // What the agency said then, and what it says now. Shown only where there is something to show.
  function revisionsHtml(ind, limit) {
    if (!REV || !REV.items) return "";
    var mine = REV.items.filter(function (i) { return i.id === ind.id; }).slice(0, limit || 6);
    if (!mine.length) return "";
    var rows = mine.map(function (i) {
      var dir = i.change > 0 ? "up" : i.change < 0 ? "down" : "";
      return "<tr><th scope=\"row\">" + esc(i.label) + "</th>" +
        "<td>" + esc(fmtI(i.was, ind)) + "</td>" +
        "<td>" + esc(fmtI(i.now, ind)) + "</td>" +
        '<td class="chg ' + dir + '">' + esc((i.change > 0 ? "+" : "\u2212") + fmtRaw(Math.abs(i.change), ind.unit, dpOf(ind))) + "</td>" +
        "<td>" + esc(isoToText(i.noticed)) + "</td></tr>";
    }).join("");
    return '<section id="revisions"><h2 class="section-title">How this figure has been revised</h2>' +
      '<p class="hint">Statistical agencies restate figures as more information arrives. Each row is a value that changed after ' +
      'it had already been published here, newest first. <a href="/about#revisions">How this is recorded</a>.</p>' +
      '<div class="tablewrap"><table class="dtable revtable"><caption class="sr-only">Revisions to ' + esc(ind.name) + '</caption><thead><tr>' +
      "<th scope=\"col\">Period</th><th scope=\"col\">Was</th><th scope=\"col\">Became</th><th scope=\"col\">Change</th><th scope=\"col\">Date</th>" +
      "</tr></thead><tbody>" + rows + "</tbody></table></div></section>";
  }

  // ---- MBIE regional metrics (data/regional_metrics.json) -------------------------------
  // The New Zealand series become ordinary indicators (ids start "m_") so they get Trends cards and their own pages.
  var JOBS = ["unemployment", "participation", "employment", "underutilisation", "neet", "wages"];
  var JOBS_LABEL = { unemployment: "Unemployment rate", participation: "Participation rate", employment: "Employment growth (annual)", underutilisation: "Underutilisation rate",
                     neet: "Young people not in work or study", wages: "Wage growth (annual)" };
  // Underutilisation and NEET are deliberately absent: they are now quarterly Stats NZ indicators of their own, and
  // promoting the annual MBIE versions too put two different charts with the same title on the page. They are still
  // used for the regional comparisons below, which is the only place the MBIE figures belong.
  var M_NATIONAL = ["rent", "consents", "dwellings", "rent_aff", "mort_aff", "dep_aff", "income_median", "income_mean", "cp_bhc", "cp_ahc", "cp_hardship", "cp_severe", "crime_total", "crime_burglary", "crime_vehicle", "crime_assault", "leavers_l2", "leavers_l3"];
  var M_END = { June: "-06-30", March: "-03-31", August: "-08-31", December: "-12-31", "census year": "-03-31" };

  // Two files in the same layout (MBIE regional series, Stats NZ child poverty) are merged into one set of groups and metrics.
  function loadMetrics() {
    var get = function (f) { return fetch(f).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }); };
    return Promise.all([get("data/regional_metrics.json"), get("data/child_poverty.json")]).then(function (res) {
      var a = res[0], b = res[1];
      if (!a || !a.metrics) return b && b.metrics ? b : null;
      if (b && b.metrics) {
        Object.keys(b.metrics).forEach(function (k) { a.metrics[k] = b.metrics[k]; });
        a.groups = a.groups.concat(b.groups);
      }
      return a;
    }).catch(function () { return null; });   // a file of the wrong shape loses the regional measures, not the page
  }
  function mSource(M, g) { return { source: (g && g.source) || M.source, url: (g && g.url) || M.url, licence: (g && g.licence) || M.licence }; }
  function mPeriod(m, y) { return m.yearEnd === "census year" ? "census " + y : "year to " + m.yearEnd + " " + y; }
  function mDate(m, y) { return y + (M_END[m.yearEnd] || "-06-30"); }

  function addMbie(data, M) {
    if (!M || !M.metrics || !data) return;
    M_NATIONAL.forEach(function (id) {
      var m = M.metrics[id];
      if (!m) return;
      var series = [];
      m.years.forEach(function (y, i) {
        if (m.national[i] != null) series.push({ date: mDate(m, y), label: m.yearEnd === "census year" ? "Census " + y : "Year to " + m.yearEnd + " " + y, value: m.national[i] });
      });
      if (series.length < 2) return;
      CFG["m_" + id] = { label: m.label, tip: m.why };
      NOTES["m_" + id] = [m.note, m.why];
      var gs = mSource(M, M.groups.filter(function (g) { return g.id === m.group; })[0]);
      data.indicators.push({ id: "m_" + id, name: m.label, unit: m.unit, frequency: "Annual", source: gs.source, url: gs.url, series: series });
    });
  }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  // A box with its own scrollbar cannot be scrolled without a pointer unless it can take focus, but a
  // wrapper that is not currently scrolling is just a dead tab stop in the middle of the page. So decide
  // per element, after layout, and again whenever the width changes.
  function markScrollers(root) {
    var ws = (root || document).querySelectorAll(".tablewrap");
    for (var i = 0; i < ws.length; i++) {
      var w = ws[i];
      if (w.scrollWidth > w.clientWidth + 1) {
        // Named by its caption where it has one, and otherwise by the heading it sits under — the briefing
        // tables carry the group name in a preceding h2 rather than a caption.
        var cap = w.querySelector("caption");
        var prev = w.previousElementSibling;
        while (prev && !/^H[1-6]$/.test(prev.tagName)) prev = prev.previousElementSibling;
        var name = (cap && cap.textContent) || (prev && prev.textContent) || "Table";
        w.setAttribute("tabindex", "0");
        w.setAttribute("role", "region");
        w.setAttribute("aria-label", name + " (scrollable)");
      } else {
        w.removeAttribute("tabindex");
        w.removeAttribute("role");
        w.removeAttribute("aria-label");
      }
    }
  }

  // A table inside a closed <details> has no width to measure, so look again when one opens.
  document.addEventListener("toggle", function (e) { if (e.target && e.target.open) markScrollers(e.target); }, true);

  var scrollSweep;
  window.addEventListener("resize", function () {
    clearTimeout(scrollSweep);
    scrollSweep = setTimeout(function () { markScrollers(); }, 150);
  });

  // 1.4.13 Dismissible. All three tooltips overlay other content, so none of them qualifies for the
  // exemption and each has to go away on Escape without moving the pointer or the focus. The chart
  // readout handles its own Escape (it needs to clear the measurement too); these two are handled here.
  // The region-row tip is driven purely by CSS :hover/:focus-within, so it needs a class to suppress it,
  // cleared as soon as the pointer or focus leaves the row — otherwise it would never come back.
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    var t = document.querySelectorAll(".maptip.on");
    for (var i = 0; i < t.length; i++) t[i].className = "maptip";
    var row = document.querySelector(".rrow:hover, .rrow:focus-within");
    if (row) row.classList.add("esc-hide");
  });
  document.addEventListener("pointerleave", function (e) {
    if (e.target && e.target.classList && e.target.classList.contains("rrow")) e.target.classList.remove("esc-hide");
  }, true);
  document.addEventListener("focusout", function (e) {
    var row = e.target && e.target.closest ? e.target.closest(".rrow") : null;
    if (row) row.classList.remove("esc-hide");
  });

  // ---- formatting ---------------------------------------------------------

  function isoToText(iso) {
    var p = iso.split("-");
    return parseInt(p[2], 10) + " " + MON[parseInt(p[1], 10) - 1] + " " + p[0];
  }

  // A point shows its own label (e.g. "2026 Q2") if it has one, else its date.
  function fmtDate(p) { return p.label || isoToText(p.date); }

  // Writes the footer "Last refreshed" stamps from data.json. It is called as soon as the file arrives, rather than
  // at the end of a long render chain: a page that failed later in that chain used to keep the dash it was built with.
  var ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
  function showRefreshed(data) {
    if (!data || !ISO_DAY.test(String(data.updated || ""))) return;
    var text = isoToText(data.updated);
    if ($("updated")) $("updated").textContent = text;
    if ($("updated-top")) $("updated-top").textContent = text;
  }

  // The at-risk file's "updated" is the day the model's data runs to, not the day the file was built (see
  // scripts/update_data.py), so it is said in words under the section heading. A file without it gets no line.
  var MONTH_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December"];
  function vintageLine(d) {
    var grid = $("atrisk-grid");
    if (!grid || !d || !ISO_DAY.test(String(d.updated || ""))) return;
    var m = d.updated.split("-"), month = MONTH_LONG[parseInt(m[1], 10) - 1];
    if (!month) return;
    var p = $("atrisk-vintage");
    if (!p) {
      p = document.createElement("p");
      p.id = "atrisk-vintage";
      p.className = "source";
      grid.parentNode.insertBefore(p, grid);
    }
    p.textContent = "Model estimated on data to " + parseInt(m[2], 10) + " " + month + " " + m[0] + ".";
  }

  // How often a new reading is expected, in days. A downloaded series is only called behind once its newest reading
  // is past twice this, because a quarterly series is normally two or three months behind the calendar.
  var CADENCE_DAYS = { Daily: 1, Weekly: 7, Monthly: 31, Quarterly: 92, Annual: 366 };
  // Series fed by a file uploaded by hand ("repo_copy") have no recent download by design, so only the age of the
  // newest reading can say anything, and it has to be well past what a slow publisher would explain.
  var COPY_OVERDUE_DAYS = { Daily: 14, Weekly: 35, Monthly: 124, Quarterly: 276, Annual: 1100 };
  // For a downloaded series the note needs both signs of trouble: the nightly job's last successful fetch
  // (last_fetch_ok) is more than two nights old, and the newest reading is well past the series' cadence.
  function staleNote(ind) {
    var cad = ind && CADENCE_DAYS[ind.frequency];
    if (!cad || !ind.series || !ind.series.length) return "";
    var l = latest(ind);
    if (!l || !ISO_DAY.test(String(l.date || ""))) return "";
    var today = Math.floor(Date.now() / 86400000);
    var day = function (iso) { var p = iso.split("-"); return Date.UTC(+p[0], +p[1] - 1, +p[2]) / 86400000; };
    var age = today - day(l.date);
    if (ind.fetched_from === "repo_copy") {
      if (age <= COPY_OVERDUE_DAYS[ind.frequency]) return "";
      return '<p class="context">The newest reading is ' + esc(fmtDate(l)) + ", about " + Math.round(age / 30.44) +
        " months old, and may be out of date.</p>";
    }
    if (!ISO_DAY.test(String(ind.last_fetch_ok || ""))) return "";
    if (today - day(ind.last_fetch_ok) <= 2 || age <= 2 * cad) return "";
    return '<p class="context">The nightly update has not refreshed this series since ' + esc(isoToText(ind.last_fetch_ok)) +
      ". The newest reading is " + esc(fmtDate(l)) + " and may be out of date.</p>";
  }

  // Displayed numbers use a true minus sign (U+2212), so they match the +/− in the change lines and line up in a column.
  // Raw values are untouched: the CSV downloads write p.value, not this.
  function fmt(v, unit, dp) { return fmtRaw(v, unit, dp).replace(/^-/, "−"); }
  function fmtRaw(v, unit, dp) {
    if (unit === "NZ$") return "$" + Math.round(v).toLocaleString("en-NZ");
    if (unit === "NZ$m") return v >= 1000 ? "$" + (v / 1000).toFixed(1) + " billion" : "$" + Math.round(v).toLocaleString("en-NZ") + " million";
    if (unit === "units") return Math.round(v).toLocaleString("en-NZ");
    if (unit === "US$/t") return "US$" + Math.round(v).toLocaleString("en-NZ");
    if (unit === "NZ$/h") return "$" + Number(v).toFixed(2);
    if (unit === "NZ$/wk") return "$" + Math.round(v).toLocaleString("en-NZ");
    if (unit === "people") return Math.round(v).toLocaleString("en-NZ");
    if (unit === "000") return Math.round(v * 1000).toLocaleString("en-NZ");
    if (unit === "Gini") return Number(v).toFixed(3);
    if (unit === "ratio") return Number(v).toFixed(2);
    if (unit === "dec1") return Number(v).toFixed(1);
    if (unit === "ha") return v >= 1e6 ? (v / 1e6).toFixed(2) + " million ha" : Math.round(v).toLocaleString("en-NZ") + " ha";
    if (unit === "index") return v >= 1000 ? Math.round(v).toLocaleString("en-NZ") : Number(v).toFixed(1);
    var n = dp != null ? Number(v).toFixed(dp) : Number(v).toFixed(2).replace(/0$/, "");
    return unit === "%" ? n + "%" : n;
  }

  // Decimal places for an indicator. Rates are published to one decimal, so that is the default; policy and
  // market rates move in basis points and are quoted to two. Keeping values and their changes on the same
  // setting stops "+0.13 pp" appearing beside "-0.4 pp" in one row.
  function dpOf(ind) {
    var c = CFG[(ind || {}).id] || {};
    if (c.dp != null) return c.dp;
    return (ind || {}).unit === "%" ? 1 : null;
  }
  function fmtI(v, ind) { return fmt(v, (ind || {}).unit, dpOf(ind)); }

  // A value rounded the way it is displayed, for comparing two readings as a reader sees them.
  function asShown(v, ind) {
    var u = (ind || {}).unit, dp = u === "%" ? dpOf(ind) : u === "index" ? (v >= 1000 ? 0 : 1) : u === "Gini" ? 3 : null;
    return dp == null ? v : Number(Number(v).toFixed(dp));
  }

  // "vs the previous quarter", said in the indicator's own frequency, for the one figure on a detail page that
  // compares with the reading before rather than with a year earlier.
  function prevLabel(ind) {
    var f = String((ind || {}).frequency || "").toLowerCase();
    return f.indexOf("month") === 0 ? "vs previous month"
      : f.indexOf("quarter") === 0 ? "vs previous quarter"
      : f.indexOf("annual") === 0 || f.indexOf("year") === 0 ? "vs previous year"
      : "vs previous reading";
  }

  // The unit in brackets after a chart title, unless the name already carries it.
  function unitSuffix(ind) {
    var u = (ind || {}).unit, n = (ind || {}).name || "";
    if (!u || u === "units" || u === "dec1" || u === "000") return "";
    if (n.toLowerCase().indexOf(String(u).toLowerCase()) >= 0) return "";
    if (u === "%" && /%|percent|rate|inflation|growth/i.test(n)) return "";
    return " (" + u + ")";
  }

  // ---- metrics ------------------------------------------------------------

  function latest(ind) { return ind.series[ind.series.length - 1]; }

  // Last point on or before 31 Dec of the previous year.
  function baseline(s) {
    var cutoff = (parseInt(s[s.length - 1].date.slice(0, 4), 10) - 1) + "-12-31", base = null;
    s.forEach(function (p) { if (p.date <= cutoff) base = p; });
    return base;
  }

  // A difference between two quarterly growth rates reads as if annual growth had fallen by that much, so for these the
  // change is given as the rate a year earlier.
  function wasText(ind, chg) {
    var ref = yearAgoOf(ind);
    if (!(CFG[ind.id] || {}).sayWas || !chg || !ref) return null;
    return { text: (chg.dir === "up" ? "up from " : chg.dir === "down" ? "down from " : "same as ") + fmtI(ref.value, ind), dir: chg.dir };
  }

  // Change vs previous point ("prev") or since last year end ("ytd").
  function delta(ind, mode) {
    var s = ind.series;
    // "year" compares with a year earlier. The headline tiles all use it, so that one row of figures can be
    // scanned: it used to mix change since the last year end, change on the previous quarter and change on the
    // previous month, which are three different questions sitting side by side.
    if (mode === "year") return deltaVs(ind, yearAgoOf(ind), (CFG[ind.id] || {}).bp ? "ytd" : "prev");
    return deltaVs(ind, mode === "ytd" ? baseline(s) : s[s.length - 2], mode);
  }

  function deltaVs(ind, ref, mode) {
    var last = latest(ind);
    if (!ref) return null;
    var dp = dpOf(ind) == null ? 2 : dpOf(ind);
    // Percentages are compared as displayed. Working from the unrounded values printed "no change" beside
    // "3.3%, down from 3.4%", and a reader who subtracts the two figures on the page should get this one.
    var diff = ind.unit === "%" && mode !== "ytd" ? asShown(last.value, ind) - asShown(ref.value, ind) : last.value - ref.value;
    var abs = Math.abs(diff);
    var sign = diff > 0 ? "+" : diff < 0 ? "−" : "";
    // Counts are reported as a plain difference. A percentage change on a flow that can be near zero or negative
    // (net migration passed through both) produces figures like "+206%", or a meaningless sign.
    var count = ind.unit === "people" || ind.unit === "units" || ind.unit === "000";
    // Percent series: points. Balances (can be negative): change in NZ$ billion. Everything else: % change.
    var text = ind.unit === "%"
      ? (mode === "ytd" ? sign + Math.round(abs * 100) + " bp" : sign + abs.toFixed(dp) + " pp")
      : ind.unit === "NZ$bn" ? sign + "NZ$" + abs.toFixed(2) + "bn"
      : ind.unit === "Gini" ? sign + abs.toFixed(3)
      : count ? sign + fmtRaw(abs, ind.unit)
      : sign + (abs / Math.abs(ref.value) * 100).toFixed(1) + "%";
    // A change that rounds away to nothing should not carry a direction it cannot support.
    if (/^[+−]?[0,.]*$/.test(text.replace(/[^\d+−,.]/g, ""))) return { text: "no change", dir: "flat" };
    return { text: text, dir: diff > 0 ? "up" : diff < 0 ? "down" : "flat" };
  }

  // The change a question row shows, if that row shows one: "yoy" against a year ago, "yoybp" the same in basis
  // points (for the OCR), "delta" against the previous period, "ytd" since the last year end.
  function rowChange(ind, kind) {
    if (kind === "delta") return delta(ind, "prev");
    if (kind === "ytd") return delta(ind, "ytd");
    if (kind === "yoy") return deltaVs(ind, yearAgoOf(ind), "prev");
    if (kind === "yoybp") return deltaVs(ind, yearAgoOf(ind), "ytd");
    return null;
  }

  function metric(ind, kind) {
    var s = ind.series, d, i;
    if (kind === "latest") return fmtI(latest(ind).value, ind);
    if (kind === "delta") { d = delta(ind, "prev"); return d ? d.text : "–"; }
    if (kind === "ytd") { d = delta(ind, "ytd"); return d ? d.text : "–"; }
    if (kind === "yoy" || kind === "yoybp") { d = rowChange(ind, kind); return d ? d.text : "–"; }
    if (kind === "inband") {
      var cv = latest(ind).value;
      return cv > 3 ? "No: " + (cv - 3).toFixed(1) + " pp above" : cv < 1 ? "No: " + (1 - cv).toFixed(1) + " pp below" : "Yes";
    }
    if (kind === "lastchange") {
      for (i = s.length - 1; i > 0; i--) if (s[i].value !== s[i - 1].value) return fmtDate(s[i]);
      return "No change in period";
    }
    if (kind === "range") {
      // The label says 12 months, so use the last 12 points, not the whole history.
      var v = s.slice(-12).map(function (p) { return p.value; });
      return fmtI(Math.min.apply(null, v), ind) + "–" + fmtI(Math.max.apply(null, v), ind);
    }
    return "–";
  }

  // A policy rate holds between decisions, and the series ends with the latest day, so "the reading before" is
  // usually the same rate and says "unchanged" the morning after a rise. What a reader wants is the previous
  // different rate and the day this one took effect. Null for other series, and when no change is in the data held.
  function rateMove(ind) {
    if (!(CFG[ind.id] || {}).step) return null;
    var s = ind.series || [];
    for (var i = s.length - 1; i > 0; i--) {
      if (s[i].value !== s[i - 1].value) {
        return { from: s[i - 1].value, since: s[i], way: s[i].value > s[i - 1].value ? "up" : "down",
                 change: deltaVs(ind, s[i - 1], "ytd") };
      }
    }
    return null;
  }
  function moveText(ind, m) {
    return fmtI(latest(ind).value, ind) + ", " + m.way + " from " + fmtI(m.from, ind) + "; in effect from " + fmtDate(m.since);
  }

  // A period takes "in" ("in 2026 Q3"); a single day takes "on".
  function whenText(p) {
    if (!p.label) return "on " + isoToText(p.date);
    return /^Year to /.test(p.label) ? "in the year to " + p.label.slice(8) : "in " + p.label;
  }

  // Auto-written caption: updates itself whenever the data changes.
  // "was" for a singular indicator name, "were" for a plural one.
  function wasWere(name) {
    if (/\binflation\b/i.test(name)) return "was";   // "Tradables inflation" is one rate, whatever its first word
    var head = String(name).split(/[ (]/)[0];
    return /s$/i.test(head) && !/ss$/i.test(head) ? "were" : "was";
  }

  function caption(ind) {
    var s = ind.series || [];   // the at-risk cards pass chartPng a title and source but no series
    if (s.length < 2) return "";
    var move = rateMove(ind);
    if (move) return ind.name + " is " + moveText(ind, move) + ".";
    if (ind.unit === "ratio") return captionText(ind, s) + " Above 1 means more affordable than in 2012; below 1, less.";
    return captionText(ind, s);
  }
  function captionText(ind, s) {
    var last = s[s.length - 1], prev = s[s.length - 2], diff = last.value - prev.value;
    var base = ind.name + " " + wasWere(ind.name) + " " + fmtI(last.value, ind) + " " + whenText(last);
    // Two readings that round to the same displayed figure are not "up from" one another, however the raw
    // values compare: the Assault card read "was 56 ... up from 56".
    var shown = fmtI(last.value, ind) === fmtI(prev.value, ind);
    if (diff === 0 || shown) return base + ", " + (shown && diff !== 0 ? "little changed since " : "unchanged since ") + fmtDate(prev) + ".";
    return base + ", " + (diff > 0 ? "up" : "down") + " from " + fmtI(prev.value, ind) + " " + whenText(prev) + ".";
  }

  // ---- "new reading since your last visit" ----------------------------------------
  // We remember the newest date shown for each indicator. A tile gets a blue dot if its date is
  // newer than the one remembered from the previous visit. The baseline is kept for the browser
  // tab's session, so a refresh doesn't clear the dots; a new visit does. Storage can be blocked
  // (private windows), so every access is wrapped and the dots simply don't appear.
  var seenBase = {};
  function initSeen(data) {
    try {
      var base = sessionStorage.getItem("nzv.base");
      if (base === null) base = localStorage.getItem("nzv.seen") || "{}";
      sessionStorage.setItem("nzv.base", base);
      seenBase = JSON.parse(base) || {};
      var now = {};
      data.indicators.forEach(function (i) { if (!i.placeholder && i.series.length) now[i.id] = latest(i).date; });
      localStorage.setItem("nzv.seen", JSON.stringify(now));
    } catch (e) { seenBase = {}; }
  }
  function isNew(ind) {
    return !ind.placeholder && ind.series.length && seenBase[ind.id] && latest(ind).date > seenBase[ind.id];
  }

  // ---- components ---------------------------------------------------------

  function tile(ind) {
    var c = CFG[ind.id] || { label: ind.name, tip: "" };
    var el = document.createElement(ind.placeholder ? "div" : "a");
    el.className = "tile";
    if (!ind.placeholder) el.href = indHref(ind.id);
    if (ind.placeholder) {  // not connected yet: no figures, just the label
      el.className += " soon";
      el.innerHTML = '<div class="tile-top"><span class="label" title="' + esc(c.tip) + '">' + esc(c.label) + "</span></div>" +
        '<div class="tile-value">–</div><span class="tag">Coming soon</span><span class="sr-only">' + esc(c.tip) + "</span>";
      return el;
    }
    var chg = c.change ? delta(ind, c.change) : null, cx = context(ind), note = c.changeNote || "";
    var move = rateMove(ind), period = fmtDate(latest(ind));
    if (move) {
      period = "In effect from " + fmtDate(move.since);
      chg = { text: move.way + " from " + fmtI(move.from, ind), dir: move.change.dir };
      note = "";
    }
    var was = wasText(ind, chg);
    if (was) { chg = was; note = "a year ago"; }
    el.innerHTML =
      '<div class="tile-top"><span class="label" title="' + esc(c.tip) + '">' + esc(c.label) + "</span>" +
      (isNew(ind) ? '<span class="newdot" title="New reading since your last visit" role="img" aria-label="New reading since your last visit"></span>' : "") + "</div>" +
      '<div class="tile-value">' + esc(fmtI(latest(ind).value, ind)) +
        (c.suffix ? " <small>" + esc(c.suffix) + "</small>" : "") + "</div>" +
      '<div class="tile-meta"><span>' + esc(period) + "</span>" +
        (chg ? '<span class="chg chgm ' + chg.dir + '"><span class="chgv">' + esc(chg.text) + "</span> " +
          esc(note) + "</span>" : "") + "</div>" +
      (cx ? '<div class="tile-note">' + esc(cx.text) + "</div>" : "") +
      '<span class="sr-only">' + esc(c.tip) + "</span>";
    return el;
  }

  function question(q, by) {
    var el = document.createElement("article"), html = "", sample = false;
    el.className = "qcard";
    q.rows.forEach(function (r) {
      var ind = by[r[1]];
      if (!ind) return;
      if (ind.placeholder) { sample = true; return; }
      var yr = parseInt(latest(ind).date.slice(0, 4), 10) - 1;
      var dd = rowChange(ind, r[2]);
      html += '<div class="qrow"><span>' + esc(r[0].replace("{y}", yr)) + "</span><b" + (dd ? ' class="chg ' + dd.dir + '"' : "") + ">" + esc(metric(ind, r[2])) + "</b></div>";
    });
    var ans = null;
    try { ans = q.answer ? q.answer(by) : null; } catch (e) { ans = null; }   // a missing series must not take the card down
    el.innerHTML = "<h3>" + esc(q.title) + (sample ? ' <span class="tag">Coming soon</span>' : "") + "</h3>" +
      (ans ? '<p class="qans"><b>' + esc(ans.verdict) + "</b> " + esc(ans.detail) + "</p>" : "") +
      (sample && !html ? '<p class="soon-text">Not connected to official data yet.</p>' : html) +
      '<p class="qnote">' + esc(q.note) + '</p><a class="qlink" href="' + esc(indHref(q.link)) + '" aria-label="Full history: ' + esc(q.title) + '">Full history →</a>';
    return el;
  }

  // The card heading used to be a hard-coded h2 wherever the card appeared, so on the dashboard every chart
  // card was a sibling of "Trends" rather than a child of its own h3 group, and a reader navigating by
  // heading got a flat, inverted outline across about 90 headings. The level now comes from the caller, the
  // way ctitle() already does it on region pages.
  function trendCard(ind, level) {
    var lvl = level || 2;
    var el = document.createElement("article");
    el.className = "card";
    el.id = "trend-" + ind.id;
    el.innerHTML =
      "<h" + lvl + ">" + (ind.placeholder ? esc(ind.name) : '<a href="' + esc(indHref(ind.id)) + '">' + esc(ind.name) + "</a>") + ' <span class="tag">' + esc(ind.frequency) + "</span>" + ownTag(ind.id) +
        (ind.placeholder ? ' <span class="tag">Coming soon</span>' : "") + "</h" + lvl + ">" +
      (ind.placeholder ? '<p class="soon-text">Not connected to official data yet.</p>'
        : '<div class="chart-host"></div>') +
      (ind.placeholder ? "" : '<p class="summary">' + esc(caption(ind)) + "</p>") +
      '<p class="source">' + (ind.placeholder ? "Planned source: " : "Source: ") + '<a href="' + esc(ind.url) + '">' + esc(ind.source) + "</a>" +
        (ind.placeholder ? "" : " · " + esc(fmtDate(latest(ind))) + ' · <a href="' + esc(indHref(ind.id)) + '" aria-label="Full history of ' + esc((CFG[ind.id] || {}).label || ind.name) + '">Full history</a>') + "</p>";
    return el;
  }

  // ---- context notes ("highest since...") and recession bands --------------------------

  // "Mar 2019", or the point's own label ("2022 Q3").
  function monthYear(p) { return p.label ? (/^Year to /.test(p.label) ? "the y" + p.label.slice(1) : p.label) : (MON[parseInt(p.date.slice(5, 7), 10) - 1] + " " + p.date.slice(0, 4)); }

  // How far back the last reading that beat this one has to be before the badge is worth printing.
  // A year used to be enough, which on a quarterly series is four observations — so the site printed
  // "Building consents 9,996 | +490 vs a year ago | Lowest since 2025 Q3" and three others like it, each
  // badge contradicting the change figure sitting beside it and reading as an algorithm manufacturing
  // significance. Monthly series are noisier per observation, so they need a longer span to mean anything.
  var MIN_LOOKBACK_YEARS = { Quarterly: 3, Monthly: 5, Weekly: 5, Daily: 5, Annual: 5 };
  var DEFAULT_LOOKBACK_YEARS = 3;

  // Two series where no look-back makes the badge honest. potential_growth is a Beveridge-Nelson trend
  // rather than a capacity estimate, so "Lowest since 2009" on it is the most quotable wrong number on the
  // site. The output gap's latest quarter is the previous quarter's unemployment-implied figure carried
  // forward, so a badge about it describes a value that was never estimated from that quarter's data.
  // Both can be narrowed once the labelling and the carry-forward are fixed at source.
  var NO_BADGE = { potential_growth: 1, output_gap: 1 };

  // Finds the last time the series was above (or below) its latest value and reports the longer look-back.
  // Returns null when that is too recent to say anything, by the thresholds above.
  function context(ind) {
    if (NO_BADGE[ind.id]) return null;
    var s = (ind.series || []).filter(function (p) { return !p.synthetic; });
    if (s.length < 8) return null;
    var last = s[s.length - 1], now = asShown(last.value, ind), best = null, dayMs = 864e5;
    ["Highest", "Lowest"].forEach(function (kind) {
      var hit = null, tie = null;
      for (var i = s.length - 2; i >= 0; i--) {
        var v = asShown(s[i].value, ind);
        if (kind === "Highest" ? v > now : v < now) { hit = s[i]; break; }
        if (v === now && !tie) tie = s[i];
      }
      var from = hit ? hit.date : s[0].date;
      if (!best || from < best.from) best = { kind: kind, hit: hit, from: from, tie: tie };
    });
    var minYears = MIN_LOOKBACK_YEARS[ind.frequency] || DEFAULT_LOOKBACK_YEARS;
    if (Date.parse(last.date) - Date.parse(best.from) < minYears * 365.25 * dayMs) return null;
    // A record that has been matched since is only an equal record. Unemployment read "Highest since 2013 Q3" at a rate
    // it had also reached in 2015 Q3.
    var low = best.kind.toLowerCase(), eq = best.tie ? "equal " : "", also = "";
    if (best.tie) also = ", a level also reached in " + monthYear(best.tie);
    if (best.hit) {
      return { text: (best.tie ? "Equal " + low : best.kind) + " since " + monthYear(best.hit),
               sentence: "This is the " + eq + low + " reading since " + monthYear(best.hit) + also + "." };
    }
    var yrs = Math.floor((Date.parse(last.date) - Date.parse(s[0].date)) / (365.25 * dayMs));
    return { text: (best.tie ? "Equal " + low : best.kind) + " in " + yrs + "+ years",
             sentence: "This is the " + eq + low + " reading in the " + yrs + "+ years of data held here (back to " + fmtDate(s[0]) + ")" + also + "." };
  }

  // Recession bands are worked out from the real GDP series: two or more quarters in a row of falling output.
  var recessions = [];
  function findRecessions(data) {
    recessions = [];
    var g = data.indicators.filter(function (i) { return i.id === "gdp"; })[0];
    if (!g || !g.series || g.series.length < 3) return;
    var q = g.series, i = 0;
    while (i < q.length) {
      if (q[i].value < 0) {
        var j = i;
        while (j + 1 < q.length && q[j + 1].value < 0) j++;
        if (j > i) {
          var d0 = new Date(Date.parse(q[i].date));
          d0.setUTCDate(1); d0.setUTCMonth(d0.getUTCMonth() - 2);
          recessions.push({ from: i > 0 ? q[i - 1].date : d0.toISOString().slice(0, 10), to: q[j].date });
        }
        i = j + 1;
      } else i++;
    }
  }

  // Save a chart as a PNG, exactly as currently shown (time range included), with a title and source line.
  // paint-order matters: the high/low labels draw a white stroke behind the glyphs, and without it that halo
  // paints over the text, so a saved chart showed those labels as white-on-white ghosts.
  var SVG_PROPS = ["fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-linejoin", "stroke-linecap", "stroke-opacity", "fill-opacity", "opacity", "paint-order", "font-family", "font-size", "font-weight"];
  function wrapLines(g, text, maxW, maxLines) {
    var words = String(text).split(" "), lines = [], cur = "";
    words.forEach(function (w) {
      var t = cur ? cur + " " + w : w;
      if (g.measureText(t).width > maxW && cur) { lines.push(cur); cur = w; } else cur = t;
    });
    if (cur) lines.push(cur);
    if (lines.length > maxLines) { lines = lines.slice(0, maxLines); lines[maxLines - 1] = lines[maxLines - 1].replace(/\s*\S*$/, "") + "…"; }
    return lines;
  }
  function saveChart(host, ind, sourceText) {
    chartPng(host, ind, sourceText, function (blob) {
      var link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = "nz-vitals-" + String(ind.id || ind.name || "chart").toLowerCase()
        .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") + ".png";
      document.body.appendChild(link); link.click(); link.remove();
      setTimeout(function () { URL.revokeObjectURL(link.href); }, 10000);
    });
  }

  // Draws the chart as a PNG and hands the blob to cb. Saving it and copying it to the clipboard are the same
  // picture, so they share this: title, subtitle, the chart itself, then the source and this site's address, which
  // is what makes a copied chart worth anything to us once it is in somebody else's article.
  function chartPng(host, ind, sourceText, cb) {
    var svg = host && host.querySelector("svg");
    if (!svg) return;
    var clone = svg.cloneNode(true), a = svg.querySelectorAll("*"), b = clone.querySelectorAll("*"), drop = [], i;
    for (i = 0; i < a.length; i++) {
      if (a[i].getAttribute("visibility") === "hidden") { drop.push(b[i]); continue; }
      var cs = getComputedStyle(a[i]);
      for (var k = 0; k < SVG_PROPS.length; k++) b[i].style.setProperty(SVG_PROPS[k], cs.getPropertyValue(SVG_PROPS[k]));
    }
    drop.forEach(function (n) { n.remove(); });
    clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    clone.removeAttribute("tabindex");
    var box = svg.viewBox.baseVal;   // a drawing sized by CSS has a viewBox but no width or height
    var w = parseInt(svg.getAttribute("width"), 10) || box.width, h = parseInt(svg.getAttribute("height"), 10) || box.height;
    clone.setAttribute("width", w); clone.setAttribute("height", h);
    var ci = CFG[ind.id] || {}, thin = ci.palette === "authors";   // the authors' second line is a thin solid one, not a dashed one
    var sub = ind.summary ? ind.summary : ind.compare
      ? (thin ? "Bold line: " : "Solid line: ") + (ci.legend || ind.name) +
        (thin ? ". Thin line: " : ". Dashed line: ") + (ci.legendB || ind.compare.name) + "."
      : caption(ind);
    var src = sourceText || ind.source || "";
    var foot = [(src ? "Source: " + src + ". " : "") + "NZ Vitals, " + SITE_HOST];
    if (ind.vintage) foot.unshift(ind.vintage);
    // The risk charts keep their key in HTML beside the drawing, so it has to be drawn again on the picture.
    var keys = (ind.key || []).map(function (name, n) {
      var bar = svg.querySelector(".rb" + n);
      return { name: name, fill: bar ? getComputedStyle(bar).fill : "#111", hatch: n === 1 };
    });
    if (svg.querySelector(".rec")) foot.push("Grey bands mark recessions (two or more quarters in a row of falling real GDP).");
    var img = new Image();
    img.onload = function () {
      var S = 2, pad = 16, W = w + pad * 2, cv = document.createElement("canvas"), g = cv.getContext("2d");
      // Everything written on the picture is measured and wrapped first, because a narrow chart (a phone) would
      // otherwise cut off the end of a line, which for the footer is the credit.
      g.font = "700 17px Helvetica, Arial, sans-serif";
      var titleLines = wrapLines(g, ind.name, W - pad * 2, 3);
      g.font = "12px Helvetica, Arial, sans-serif";
      var subLines = wrapLines(g, sub, W - pad * 2, ind.summary ? 8 : 3);
      g.font = "11px Helvetica, Arial, sans-serif";
      var footLines = [];
      foot.forEach(function (ln) { footLines = footLines.concat(wrapLines(g, ln, W - pad * 2, 6)); });
      var subY = 20 + titleLines.length * 20, keyY = subY + subLines.length * 17 + 2;
      var headH = keyY + keys.length * 18 + 6, footH = 14 + footLines.length * 16;
      cv.width = W * S; cv.height = (headH + h + footH) * S;
      g = cv.getContext("2d");
      g.scale(S, S);
      g.fillStyle = "#fff"; g.fillRect(0, 0, W, headH + h + footH);
      g.textBaseline = "top"; g.fillStyle = "#111"; g.font = "700 17px Helvetica, Arial, sans-serif";
      titleLines.forEach(function (ln, n) { g.fillText(ln, pad, 14 + n * 20); });
      g.font = "12px Helvetica, Arial, sans-serif";
      keys.forEach(function (k, n) {
        var y = keyY + n * 18;
        g.fillStyle = k.fill; g.fillRect(pad, y + 1, 14, 10);
        if (k.hatch) {   // the same stripes as the bars, so the two stay apart in greyscale
          g.strokeStyle = "rgba(255,255,255,0.75)"; g.lineWidth = 2;
          g.beginPath(); g.moveTo(pad + 2, y + 11); g.lineTo(pad + 9, y + 1); g.moveTo(pad + 7, y + 11); g.lineTo(pad + 14, y + 1); g.stroke();
        }
        g.fillStyle = "#6b6b6b"; g.fillText(k.name, pad + 20, y);
      });
      g.fillStyle = "#6b6b6b";
      subLines.forEach(function (ln, n) { g.fillText(ln, pad, subY + n * 17); });
      g.drawImage(img, pad, headH, w, h);
      g.font = "11px Helvetica, Arial, sans-serif";
      footLines.forEach(function (ln, n) { g.fillText(ln, pad, headH + h + 8 + n * 16); });
      cv.toBlob(function (blob) { if (blob) cb(blob); }, "image/png");
    };
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(clone));
  }

  // Puts the band's caption where the line is not. The label used to be pinned to the top right of the band,
  // which is fine until a series happens to end inside the band near the top - then the caption, the line and
  // the final dot all land on the same few pixels. This tries the four corners of the band and takes the one
  // with the most clearance from the series, measured only over the half of the chart that corner sits in.
  function bandLabel(text, yTop, yBot, xs, ys, left, right) {
    var mid = (left + right) / 2;
    var best = null;
    [["end", right - 4, yTop + 12, 1], ["end", right - 4, yBot - 5, 1],
     ["start", left + 4, yTop + 12, 0], ["start", left + 4, yBot - 5, 0]].forEach(function (c) {
      var worst = 1e9;
      for (var k = 0; k < xs.length; k++) {
        var onThisSide = c[3] ? xs[k] >= mid : xs[k] <= mid;
        if (!onThisSide) continue;
        var d = Math.abs(ys[k] - c[2]);
        if (d < worst) worst = d;
      }
      // The final dot is drawn larger and is the one most often collided with, so it counts for more.
      if (xs.length) {
        var endGap = Math.abs(ys[ys.length - 1] - c[2]) + (c[3] ? 0 : 60);
        if (endGap < worst) worst = endGap;
      }
      if (!best || worst > best.gap) best = { gap: worst, anchor: c[0], x: c[1], y: c[2] };
    });
    if (!best) return "";
    return '<text class="reft" x="' + best.x + '" y="' + best.y.toFixed(1) + '" text-anchor="' + best.anchor + '">' + esc(text) + "</text>";
  }

  // ---- chart with axes, target band and hover tooltip -------------------------

  // The slice of the series to show for the chosen time range.
  function windowed(ind, step) {
    if (ind.noWindow) return ind.series;   // e.g. projections, which always show every year
    var s = ind.series, out = s;
    if (rangeYears && !ind.fullRange) {
      var last = s[s.length - 1].date;
      var cut = (parseInt(last.slice(0, 4), 10) - rangeYears) + last.slice(4);
      out = s.filter(function (p) { return p.date >= cut; });
      // A step series (the OCR) holds its value between decisions, so start the
      // window with the rate that was in force on the cut-off date.
      if (step && out.length && out[0].date > cut) {
        var i = s.indexOf(out[0]);
        if (i > 0) out.unshift({ date: cut, value: s[i - 1].value });
      }
    }
    return out.length < 2 ? s.slice(-2) : out;
  }

  function niceTicks(lo, hi, n) {
    var raw = (hi - lo) / n, mag = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10)), r = raw / mag;
    var step = (r < 1.5 ? 1 : r < 3 ? 2 : r < 7 ? 5 : 10) * mag, t = [];
    for (var v = Math.ceil(lo / step - 1e-9) * step; v <= hi + 1e-9; v += step) t.push(Math.round(v / step) * step);
    return { ticks: t, step: step };
  }

  function tickText(v, unit, step) { return tickTextRaw(v, unit, step).replace(/^-/, "−"); }
  function tickTextRaw(v, unit, step) {
    var dec = Math.max(0, Math.ceil(-Math.log(step) / Math.LN10 - 1e-9));
    var n = Math.abs(v) >= 1000 ? Math.round(v).toLocaleString("en-NZ") : v.toFixed(dec);
    if (unit === "people") return v >= 1e6 ? (v / 1e6).toFixed(step >= 1e6 ? 0 : step >= 1e5 ? 1 : 2) + "m" : v >= 1e3 ? Math.round(v / 1e3) + "k" : String(Math.round(v));
    if (unit === "000") return Math.round(v) + "k";
    if (unit === "NZ$") return "$" + (Math.abs(v) >= 1000 ? Math.round(v / 1000) + "k" : String(Math.round(v)));
    if (unit === "NZ$m") return "$" + (Math.abs(v) >= 1000 ? (v / 1000).toFixed(v % 1000 ? 1 : 0) + "bn" : Math.round(v) + "m");
    if (unit === "ha") return v >= 1e6 ? (v / 1e6).toFixed(1) + "m" : v >= 1e3 ? Math.round(v / 1e3) + "k" : String(Math.round(v));
    return unit === "%" ? n + "%" : unit === "US$/t" ? "US$" + n : (unit === "NZ$/h" || unit === "NZ$/wk") ? "$" + n : n;
  }

  // Date ticks for the x axis: whole years for long spans, otherwise evenly spaced months.
  function xTicks(t0, t1, pts) {
    var out = [], YR = 365.25 * 864e5;
    // Annual series (one point a year, all on the same day, e.g. years to June): put each tick on a real
    // data point and label its year, counting back from the newest, so labels never drift from the dots.
    if (pts && pts.length >= 2) {
      var md0 = new Date(pts[0]).getUTCMonth() + "-" + new Date(pts[0]).getUTCDate(), annual = true;
      for (var j = 0; j < pts.length; j++) {
        var dj = new Date(pts[j]);
        if (dj.getUTCMonth() + "-" + dj.getUTCDate() !== md0 || (j > 0 && pts[j] - pts[j - 1] < 300 * 864e5)) { annual = false; break; }
      }
      if (annual) {
        var kk = Math.max(1, Math.ceil(pts.length / 6));
        for (var q = pts.length - 1; q >= 0; q -= kk) out.unshift({ t: pts[q], text: String(new Date(pts[q]).getUTCFullYear()) });
        return out;
      }
    }
    if (t1 - t0 > 2 * YR) {
      var y0 = new Date(t0).getUTCFullYear() + 1, y1 = new Date(t1).getUTCFullYear();
      var k = Math.max(1, Math.ceil((y1 - y0 + 1) / 6));
      for (var y = y0; y <= y1; y += k) out.push({ t: Date.UTC(y, 0, 1), text: String(y) });
    } else {
      for (var i = 0; i <= 4; i++) {
        var t = t0 + (t1 - t0) * i / 4, d = new Date(t);
        out.push({ t: t, text: MON[d.getUTCMonth()] + " " + String(d.getUTCFullYear()).slice(2) });
      }
    }
    return out;
  }

  // Change between two points of a series, worded the same way as the tiles (pp for percent series, % otherwise).
  function spanChange(ind, a, b) {
    var diff = b.value - a.value, abs = Math.abs(diff), sign = diff > 0 ? "+" : diff < 0 ? "−" : "";
    if (ind.unit === "%") return sign + Number(abs.toFixed(2)) + " pp";
    if (ind.unit === "NZ$bn") return sign + "NZ$" + abs.toFixed(2) + "bn";
    if (ind.unit === "Gini") return sign + abs.toFixed(3);
    if (a.value > 0 && b.value > 0) return sign + (abs / a.value * 100).toFixed(1) + "%";
    return sign + fmtI(abs, ind);
  }

  var uid = 0;   // unique ids for per-chart SVG defs, since several charts share a page
  function drawChart(host, ind) {
    var cfg = CFG[ind.id] || {}, step = cfg.step, clipId = "clip" + (++uid);
    var s = windowed(ind, step);
    var W = Math.max(host.clientWidth, 220), H = parseInt(host.getAttribute("data-h"), 10) || 200, L = (ind.unit === "units" || ind.unit === "NZ$m") ? 56 : (ind.unit === "NZ$/wk" || ind.unit === "people" || ind.unit === "NZ$") ? 50 : 40, R = 12, T = 14, B = 26;
    var t = s.map(function (p) { return Date.parse(p.date); });
    var span = (t[t.length - 1] - t[0]) || 1;
    var vals = s.map(function (p) { return p.value; });
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
    // An optional second line (e.g. New Zealand overall next to a region), matched by date.
    var cmap = null;
    if (ind.compare) {
      cmap = {};
      ind.compare.series.forEach(function (p) { cmap[p.date] = p.value; });
      s.forEach(function (p) { var v = cmap[p.date]; if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } });
    }
    if (cfg.band) { lo = Math.min(lo, cfg.band[0]); hi = Math.max(hi, cfg.band[1]); }
    if (cfg.ref != null) { lo = Math.min(lo, cfg.ref); hi = Math.max(hi, cfg.ref); }
    if (cfg.bars) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }   // bars are drawn from zero, so zero has to be on the axis
    var pad = (hi - lo) * 0.12 || 1;
    lo -= pad; hi += pad;
    // A capped axis, as the authors use on the output gap: one extreme quarter (Covid) would otherwise flatten
    // the other 24 years. Points beyond the cap are clipped, not dropped, so hover and the data table still show them.
    var clipped = false;
    if (cfg.clip) {
      if (lo < cfg.clip[0]) { lo = cfg.clip[0]; clipped = true; }
      if (hi > cfg.clip[1]) { hi = cfg.clip[1]; clipped = true; }
    }
    var nt = niceTicks(lo, hi, H > 260 ? 6 : 4);
    // Columns are centred on their point, so the scale is inset by half a slot at each end to keep them inside the axes.
    var inner = W - L - R, slot = cfg.bars ? inner / Math.max(s.length, 1) : 0;
    var X = function (v) { return L + slot / 2 + (v - t[0]) / span * (inner - slot); };
    var Y = function (v) { return T + (1 - (v - lo) / (hi - lo)) * (H - T - B); };
    var xs = t.map(X), ys = vals.map(Y);
    // Recession bands are quarterly, so they are left off yearly column charts where they would fall between columns.
    var rec = "";
    if (!/^region_/.test(ind.id) && !cfg.bars) {
      recessions.forEach(function (r) {
        var a = Math.max(Date.parse(r.from), t[0]), b = Math.min(Date.parse(r.to), t[t.length - 1]);
        if (b > a) rec += '<rect class="rec" x="' + X(a).toFixed(1) + '" y="' + T + '" width="' + (X(b) - X(a)).toFixed(1) + '" height="' + (H - T - B) + '"/>';
      });
    }

    // Rates like the OCR hold until the next decision, so draw them as steps.
    var d = "M" + xs[0].toFixed(1) + " " + ys[0].toFixed(1);
    for (var i = 1; i < s.length; i++) {
      if (step) d += " L" + xs[i].toFixed(1) + " " + ys[i - 1].toFixed(1);
      d += " L" + xs[i].toFixed(1) + " " + ys[i].toFixed(1);
    }
    var d2 = "";
    if (cmap) {
      s.forEach(function (p, k) {
        var v = cmap[p.date];
        if (v != null) d2 += (d2 ? " L" : "M") + xs[k].toFixed(1) + " " + Y(v).toFixed(1);
      });
    }
    // Discrete yearly figures (potential growth) read better as columns than as a line, the way the authors draw them.
    var bars = "";
    if (cfg.bars) {
      var bw = Math.max(1, slot * 0.72);
      bars = xs.map(function (x, k) {
        var y0 = Y(0), y1 = ys[k];
        return '<rect class="bar' + (k === xs.length - 1 ? " last" : "") + '" x="' + (x - bw / 2).toFixed(1) + '" y="' + Math.min(y0, y1).toFixed(1) +
          '" width="' + bw.toFixed(1) + '" height="' + Math.max(Math.abs(y1 - y0), 0.8).toFixed(1) + '"/>';
      }).join("");
    }
    var dots = cfg.bars ? "" : xs.map(function (x, k) {
      var last = k === xs.length - 1;
      if (!last && s.length > 24) return "";
      return '<circle class="dot' + (last ? " last" : "") + '" cx="' + x.toFixed(1) + '" cy="' + ys[k].toFixed(1) + '" r="' + (last ? 4 : 2.5) + '"/>';
    }).join("");

    var grid = nt.ticks.map(function (v) {
      var y = Y(v).toFixed(1);
      return '<line class="gl" x1="' + L + '" x2="' + (W - R) + '" y1="' + y + '" y2="' + y + '"/>' +
             '<text class="yt" x="' + (L - 6) + '" y="' + (Number(y) + 3.5) + '" text-anchor="end">' + esc(tickText(v, ind.unit, nt.step)) + "</text>";
    }).join("");
    // Zero line for series that cross zero (growth rates, balances).
    var zero = lo < 0 && hi > 0 ? '<line class="zero" x1="' + L + '" x2="' + (W - R) + '" y1="' + Y(0).toFixed(1) + '" y2="' + Y(0).toFixed(1) + '"/>' : "";
    var band = "", ref = "";
    if (cfg.band) {
      band = '<rect class="band" x="' + L + '" width="' + (W - L - R) + '" y="' + Y(cfg.band[1]).toFixed(1) + '" height="' + (Y(cfg.band[0]) - Y(cfg.band[1])).toFixed(1) + '"/>';
      // A shaded band with nothing to explain it is just a coloured rectangle. Charts with a reference line get
      // their label from refLabel; the rest label the band itself.
      if (cfg.bandLabel && !cfg.refLabel && W >= 320) {
        band += bandLabel(cfg.bandLabel, Y(cfg.band[1]), Y(cfg.band[0]), xs, ys, L, W - R);
      }
    }
    if (cfg.ref != null) {
      var ry = Y(cfg.ref);
      ref = '<line class="ref" x1="' + L + '" x2="' + (W - R) + '" y1="' + ry.toFixed(1) + '" y2="' + ry.toFixed(1) + '"/>' +
            (cfg.refLabel ? '<text class="reft" x="' + (W - R - 4) + '" y="' + (cfg.band ? Y(cfg.band[0]) + 12 : ry - 4).toFixed(1) + '" text-anchor="end">' + esc(cfg.refLabel) + "</text>" : "");
    }
    var xt = xTicks(t[0], t[t.length - 1], t).filter(function (k, n, arr) { return W >= 400 || arr.length < 4 || n % 2 === (arr.length - 1) % 2; }).map(function (k) {
      var x = X(k.t), a = x < L + 16 ? "start" : x > W - R - 16 ? "end" : "middle";
      return '<line class="tick" x1="' + x.toFixed(1) + '" x2="' + x.toFixed(1) + '" y1="' + (H - B) + '" y2="' + (H - B + 4) + '"/>' +
             '<text x="' + x.toFixed(1) + '" y="' + (H - 7) + '" text-anchor="' + a + '">' + esc(k.text) + "</text>";
    }).join("");

    // Where the line runs past a capped axis, mark it. A chart that quietly omits data needs a visible sign,
    // not only a note underneath: a chevron at the edge says the series continues beyond the chart.
    var offs = "";
    if (clipped) {
      vals.forEach(function (v, k) {
        var below = v < lo, above = v > hi;
        if (!below && !above) return;
        var x = xs[k], y = below ? H - B - 1 : T + 1, dir = below ? 1 : -1;
        offs += '<path class="offmk" d="M' + (x - 4).toFixed(1) + " " + (y - 4 * dir).toFixed(1) +
          "L" + x.toFixed(1) + " " + y.toFixed(1) + "L" + (x + 4).toFixed(1) + " " + (y - 4 * dir).toFixed(1) + '"/>';
      });
      if (offs) offs = '<g aria-hidden="true">' + offs + "</g>";
    }

    // A marked quarter, drawn as a dotted vertical line: the output gap uses it where the blend to the
    // unemployment-implied gap starts, as the authors' own chart does.
    var vline = "";
    if (ind.vline) {
      var vt = Date.parse(ind.vline.date);
      if (vt >= t[0] && vt <= t[t.length - 1]) {
        var vx = X(vt);
        vline = '<line class="vmark" x1="' + vx.toFixed(1) + '" x2="' + vx.toFixed(1) + '" y1="' + T + '" y2="' + (H - B) + '"/>' +
          (ind.vline.label && W >= 420 ? '<text class="vmt" x="' + (vx - 5).toFixed(1) + '" y="' + (T + 11) + '" text-anchor="end">' + esc(ind.vline.label) + "</text>" : "");
      }
    }

    // High and low of the visible range, marked on the line (like a stock chart).
    var marks = "", hilo = [];
    if (!cfg.bars && s.length >= 8 && W >= 300 && H >= 260) {
      var iHi = vals.indexOf(Math.max.apply(null, vals)), iLo = vals.indexOf(Math.min.apply(null, vals));
      [[iHi, true], [iLo, false]].forEach(function (m) {
        var k = m[0];
        if (k === s.length - 1 || (!m[1] && iLo === iHi)) return;
        if (vals[k] < lo || vals[k] > hi) return;   // off the capped axis, so there is nothing to point at
        var a = xs[k] < L + 26 ? "start" : xs[k] > W - R - 26 ? "end" : "middle", up = m[1];
        // Keep the label off the x-axis rule: a low sitting near the bottom gets its label above the point instead.
        var ly = up ? ys[k] - 9 : ys[k] + 17;
        if (!up && ly > H - B - 18) ly = ys[k] - 9;   // too near the axis rule: put it above the point
        if (ly < T + 11) ly = ys[k] + 17;             // and never above the top of the plot
        marks += '<circle class="hlm" cx="' + xs[k].toFixed(1) + '" cy="' + ys[k].toFixed(1) + '" r="4"/>' +
          '<text class="hlt" x="' + xs[k].toFixed(1) + '" y="' + ly.toFixed(1) + '" text-anchor="' + a + '">' + esc((up ? "High " : "Low ") + fmtI(vals[k], ind)) + "</text>";
        hilo.push((up ? "a high of " : "a low of ") + fmtI(vals[k], ind));
      });
    }
    // Only the full-size chart on an indicator's own page carries this line. On the dashboard's cards it was a
    // third summary of the same series, alongside the high/low markers and the sentence underneath.
    var rchg = "";
    if (s.length > 2 && H >= 280 && !cfg.growth) {
      var yrs = (t[t.length - 1] - t[0]) / 31557600000;
      rchg = '<p class="rchg"><span>Change over this range</span> <strong>' + esc(spanChange(ind, s[0], s[s.length - 1])) + "</strong> " +
        esc(fmtI(s[0].value, ind)) + " (" + esc(fmtDate(s[0])) + ") → " + esc(fmtI(s[s.length - 1].value, ind)) + " (" + esc(fmtDate(s[s.length - 1])) + ")" +
        (yrs >= 1 ? ", " + (yrs < 9.5 ? yrs.toFixed(1).replace(/\.0$/, "") : Math.round(yrs)) + " years" : "") + "</p>";
    }

    // role="img" prunes the SVG subtree, so every annotation drawn inside the chart is invisible to a
    // screen reader, and the legend naming a second series is a sibling outside the <svg> and never
    // associated. The caption covers the headline line only, so without this a reader of the inflation
    // chart is never told the target band exists — on a dashboard that leads with "Is inflation back
    // within the target band?" — and a reader of the output gap is never told a second line is there.
    // Assembled from the same flags that decided what to draw, so it cannot drift from the picture.
    var drawn = [];
    if (d2) drawn.push("a second line showing " + (cfg.legendB || (ind.compare && ind.compare.name) || "a comparison series"));
    if (cfg.band) drawn.push("a shaded band marking " + (cfg.bandLabel || "the target range"));
    if (cfg.ref != null && cfg.refLabel) drawn.push("a reference line at " + cfg.refLabel);
    if (rec) drawn.push("grey bands marking recessions");
    if (vline && ind.vline && ind.vline.label) drawn.push('a marker labelled "' + ind.vline.label + '"');
    if (hilo.length) drawn.push(hilo.join(" and ") + " marked on the line");
    if (offs) drawn.push("chevrons where the line runs past the edge of the axis");
    var alsoDrawn = drawn.length ? " Also drawn: " + drawn.join("; ") + "." : "";

    host.innerHTML = rchg +
      '<svg class="chart' + (cfg.palette ? " pal-" + cfg.palette : "") + '" viewBox="0 0 ' + W + " " + H + '" width="' + W + '" height="' + H + '" role="img" aria-label="' + esc(ind.name) + " trend chart. " + esc(caption(ind)) + esc(alsoDrawn) + ' Use the arrow keys to read each value, or hold Shift with them to measure between two dates.">' +
      (clipped ? '<clipPath id="' + clipId + '"><rect x="' + L + '" y="' + T + '" width="' + (W - L - R) + '" height="' + (H - T - B) + '"/></clipPath>' : "") +
      rec + grid + band + zero + ref + vline +
      '<line class="axis" x1="' + L + '" y1="' + (H - B) + '" x2="' + (W - R) + '" y2="' + (H - B) + '"/>' + xt +
      '<g' + (clipped ? ' clip-path="url(#' + clipId + ')"' : "") + ">" +
      (d2 ? '<path class="line2" d="' + d2 + '"/>' : "") +
      (cfg.bars ? bars : '<path class="line" d="' + d + '"/>') + dots + "</g>" + offs + marks +
      '<rect class="sel" y="' + T + '" height="' + (H - T - B) + '" visibility="hidden"/>' +
      '<line class="hline" y1="' + T + '" y2="' + (H - B) + '" visibility="hidden"/>' +
      '<circle class="hdot" r="5" visibility="hidden"/>' +
      '</svg><div class="tip" role="status"></div>' +
      (cmap ? '<div class="legend' + (cfg.palette ? " pal-" + cfg.palette : "") + '"><span><i class="lg a"></i>' + esc(cfg.legend || ind.name) +
        '</span><span><i class="lg b"></i>' + esc(cfg.legendB || ind.compare.name) + "</span></div>" : "");

    var svg = host.querySelector("svg"), hl = svg.querySelector(".hline"), hd = svg.querySelector(".hdot"), tip = host.querySelector(".tip");
    var cur = s.length - 1;

    function move(e) {
      var r = svg.getBoundingClientRect(), mx = (e.clientX - r.left) * (W / r.width), k = 0, best = Infinity;
      xs.forEach(function (x, j) { var dist = Math.abs(x - mx); if (dist < best) { best = dist; k = j; } });
      show(k);
    }
    // The readout is this chart's only live region (role="status"), and a screen reader announces every change to
    // it. Pointer movement fires many times per data point, so the text is written only when it actually changes:
    // a reader hears each new value once, not a stream of repeats while the pointer moves within one point.
    // hide() clears the cache so that bringing the readout back is announced again.
    var lastTip = null;
    function setTip(html) { if (html === lastTip) return; lastTip = html; tip.innerHTML = html; }
    function show(k) {
      cur = k;
      hl.setAttribute("x1", xs[k]); hl.setAttribute("x2", xs[k]); hl.setAttribute("visibility", "visible");
      hd.setAttribute("cx", xs[k]); hd.setAttribute("cy", ys[k]); hd.setAttribute("visibility", "visible");
      setTip("<span>" + esc(fmtDate(s[k])) + "</span><strong>" + esc(fmtI(s[k].value, ind)) + "</strong>" +
        (cmap && cmap[s[k].date] != null ? "<span>" + esc(ind.compare.name) + " " + esc(fmtI(cmap[s[k].date], ind)) + "</span>" : ""));
      var below = ys[k] < 56;
      tip.style.left = Math.min(Math.max(xs[k], 56), W - 56) + "px";
      tip.style.top = (below ? ys[k] + 12 : ys[k] - 12) + "px";
      tip.className = "tip on" + (below ? " below" : "");
    }
    function hide() {
      hl.setAttribute("visibility", "hidden"); hd.setAttribute("visibility", "hidden"); tip.className = "tip"; lastTip = null;
    }
    // Press and drag across the chart to measure the change between two dates.
    var sel = svg.querySelector(".sel"), dragA = null;
    function nearest(e) {
      var r = svg.getBoundingClientRect(), mx = (e.clientX - r.left) * (W / r.width), k = 0, best = Infinity;
      xs.forEach(function (x, j) { var dist = Math.abs(x - mx); if (dist < best) { best = dist; k = j; } });
      return k;
    }
    function measure(a, b) {
      var lo2 = Math.min(a, b), hi2 = Math.max(a, b);
      sel.setAttribute("x", xs[lo2]); sel.setAttribute("width", xs[hi2] - xs[lo2]); sel.setAttribute("visibility", "visible");
      hl.setAttribute("visibility", "hidden"); hd.setAttribute("visibility", "hidden");
      setTip((cfg.growth ? "" : "<strong>" + esc(spanChange(ind, s[lo2], s[hi2])) + "</strong>") + "<span>" + esc(fmtI(s[lo2].value, ind)) + " → " + esc(fmtI(s[hi2].value, ind)) + "</span><span>" + esc(fmtDate(s[lo2])) + " to " + esc(fmtDate(s[hi2])) + "</span>");
      tip.style.left = Math.min(Math.max((xs[lo2] + xs[hi2]) / 2, 70), W - 70) + "px";
      tip.style.top = (T + 6) + "px";
      tip.className = "tip on below";
    }
    // Measuring between two dates used to be reachable only by dragging a pointer across the chart, which
    // 2.5.7 does not allow for a function that is advertised in body text and is not inherently a drag.
    // There are now three ways in: drag, tap-then-tap, and Shift with the arrow keys. `anchor` is the
    // first of the two points, whichever way it was set.
    var anchor = null, dragMoved = false;
    function clearMeasure() { anchor = null; dragA = null; sel.setAttribute("visibility", "hidden"); }

    svg.addEventListener("pointermove", function (e) {
      if (dragA !== null) { var k = nearest(e); if (k !== dragA) { dragMoved = true; measure(dragA, k); return; } sel.setAttribute("visibility", "hidden"); }
      move(e);
    });
    svg.addEventListener("pointerdown", function (e) {
      dragA = nearest(e); dragMoved = false; sel.setAttribute("visibility", "hidden");
      try { svg.setPointerCapture(e.pointerId); } catch (x) {}
      move(e);
    });
    svg.addEventListener("pointerup", function (e) {
      // A press that did not move is a tap: the first one anchors, the second measures from it. Moving the
      // pointer off the chart clears the anchor, so a stray click never leaves the chart in a odd state.
      if (!dragMoved) {
        var k = nearest(e);
        if (anchor === null) { anchor = k; show(k); }
        else { measure(anchor, k); anchor = null; }
      } else { anchor = null; }
      dragA = null;
    });
    svg.addEventListener("pointercancel", function () { dragA = null; });
    svg.addEventListener("pointerleave", function () { if (dragA === null) { clearMeasure(); hide(); } });
    // Keyboard: Tab to the chart, then the arrow keys to step through the points, Shift with them to
    // measure between two, Escape to dismiss.
    svg.setAttribute("tabindex", "0");
    svg.addEventListener("focus", function () { show(cur); });
    svg.addEventListener("blur", function () { clearMeasure(); hide(); });
    svg.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        // 1.4.13 Dismissible. The readout and the selection both overlay the chart, and Escape has to
        // clear them without moving focus, so the reader can get back to what is underneath.
        clearMeasure(); hide();
        e.stopPropagation();
        return;
      }
      var st = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 :
               e.key === "Home" ? -s.length : e.key === "End" ? s.length : 0;
      if (!st) return;
      e.preventDefault();
      var next = Math.max(0, Math.min(s.length - 1, cur + st));
      if (e.shiftKey) {
        if (anchor === null) anchor = cur;
        cur = next;
        measure(anchor, cur);
      } else {
        clearMeasure();
        show(next);
      }
    });
  }

  // Draw now and redraw whenever the card changes width (rotation, resize) or the range changes.
  // Every large chart carries its own title inside its box.
  function csrc(name, url, extra) { return '<p class="source csrc">Source: ' + (url ? '<a href="' + esc(url) + '">' + esc(name) + "</a>" : esc(name)) + (extra ? " · " + extra : "") + "</p>"; }
  function ctitle(text, sub, lvl) { lvl = lvl || 3; return "<h" + lvl + ' class="ctitle">' + esc(text) + (sub ? ' <span class="csub">' + esc(sub) + "</span>" : "") + "</h" + lvl + ">"; }


  // Small charts for the related labour measures, shown underneath a main chart (Trends card and indicator page).
  function minisFor(exceptId, inds) {
    var list = inds.filter(function (i) { return JOBS.indexOf(i.id) >= 0 && !i.placeholder && i.id !== exceptId; });
    list.sort(function (a, b) { return JOBS.indexOf(a.id) - JOBS.indexOf(b.id); });
    if (!list.length) return null;
    var wrap = document.createElement("section");
    wrap.className = "minis";
    wrap.setAttribute("aria-label", "Other unemployment and jobs measures");
    wrap.innerHTML = '<h2 class="minis-title">Other jobs measures</h2>' +
      '<p class="hint">Each chart is scaled to its own range, so compare the figures rather than the steepness of the lines.</p>' +
      '<div class="minigrid"></div>';
    var g = wrap.querySelector(".minigrid");
    list.forEach(function (i) {
      var c = CFG[i.id] || {}, last = latest(i);
      var a = document.createElement("article");
      a.className = "card mini";
      a.innerHTML = '<h3 class="ctitle"><a href="' + esc(indHref(i.id)) + '">' + esc(JOBS_LABEL[i.id] || i.name) + "</a>" +
        (i.unit && i.unit !== "index" ? ' <span class="csub">(' + esc(i.unit) + ")</span>" : "") + "</h3>" +
        '<p class="minival"><b>' + esc(fmt(last.value, i.unit)) + "</b> <span>" + esc(fmtDate(last)) + "</span></p>" +
        '<div class="chart-host" data-h="150"></div>' + csrc(i.source, i.url);
      g.appendChild(a);
      mountChart(a.querySelector(".chart-host"), i);
    });
    return wrap;
  }

  // Three buttons under every chart: save the picture, put it on the clipboard ready to paste, or copy a link to
  // the page it lives on. A chart nobody can get out of the page is a chart nobody quotes, and every copy carries
  // the source line and this site's address with it.
  function copyText(t, done, fail) {
    var legacy = function () {
      var a = document.createElement("textarea");
      a.value = t; a.setAttribute("readonly", ""); a.style.position = "fixed"; a.style.top = "-1000px";
      document.body.appendChild(a); a.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      document.body.removeChild(a);
      if (ok) done(); else if (fail) fail();
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done, legacy);
    else legacy();
  }

  function chartTools(host, ind, sourceText) {
    if (!host || !host.parentNode || host.parentNode.querySelector(".chartbar")) return;
    if (host.getAttribute("data-h") === "150") return;   // the small cards beside the questions: too little chart to be worth taking
    var bar = document.createElement("div");
    bar.className = "chartbar";
    // Three identical "Download PNG" buttons on one page cannot be told apart by a screen reader. Each name starts
    // with the visible label (WCAG 2.5.3), so what a sighted user reads is what the name begins with.
    var what = esc(ind && ind.name ? ind.name : "this chart");
    bar.innerHTML =
      '<button type="button" class="linkbtn" data-act="png" aria-label="Download PNG of ' + what + '">Download PNG</button>' +
      '<button type="button" class="linkbtn" data-act="copy" aria-label="Copy chart: ' + what + '">Copy chart</button>' +
      '<button type="button" class="linkbtn" data-act="link" aria-label="Copy link to ' + what + '">Copy link</button>' +
      '<span class="chartsay" role="status" aria-live="polite"></span>';
    host.parentNode.appendChild(bar);
    var say = bar.querySelector(".chartsay");
    function flash(msg) {
      say.textContent = msg;
      setTimeout(function () { if (say.textContent === msg) say.textContent = ""; }, 3000);
    }
    bar.addEventListener("click", function (e) {
      var b = e.target && e.target.closest ? e.target.closest("button") : null;
      if (!b) return;
      var act = b.getAttribute("data-act");
      if (!host.querySelector("svg")) return;
      if (act === "png") { saveChart(host, ind, sourceText); flash("Saved"); return; }
      if (act === "copy") {
        // Safari only allows a clipboard write started by the click itself, so the item is handed a promise of the
        // picture rather than the picture. Where images cannot go on the clipboard at all, save the file instead.
        if (!window.ClipboardItem || !navigator.clipboard || !navigator.clipboard.write) {
          saveChart(host, ind, sourceText); flash("Images can't be copied in this browser - downloaded instead"); return;
        }
        var png = new Promise(function (res, rej) {
          var done = false;
          chartPng(host, ind, sourceText, function (blob) { done = true; res(blob); });
          setTimeout(function () { if (!done) rej(new Error("chart did not render")); }, 8000);
        });
        navigator.clipboard.write([new ClipboardItem({ "image/png": png })])
          .then(function () { flash("Copied - paste it anywhere"); })
          .catch(function () { saveChart(host, ind, sourceText); flash("Couldn't copy - downloaded instead"); });
        return;
      }
      var url = SLUGS[ind.id] ? absUrl(indHref(ind.id)) : location.href.replace(/#.*$/, "");
      copyText(url, function () { flash("Link copied"); }, function () { flash(url); });
    });
  }

  function mountChart(host, ind, sourceText) {
    var lastW = 0;
    chartTools(host, ind, sourceText);
    function render(force) {
      var w = host.clientWidth;
      if (!w || (w === lastW && force !== true)) return;
      lastW = w;
      drawChart(host, ind);
    }
    if (window.ResizeObserver) new ResizeObserver(function () { render(); }).observe(host);
    else { render(true); window.addEventListener("resize", function () { render(); }); }
    charts.push(function () { render(true); });
  }

  // ---- regional map + bars (shared by earnings and population) --------------------

  // A pane for a Regions tab that index.html does not already hold. Returns the element to draw into.
  function ensurePane(id, blurb) {
    var pane = $("pane-" + id);
    if (!pane) {
      var after = $("pane-population") || $("pane-earnings");
      if (!after) return null;
      pane = document.createElement("div");
      pane.id = "pane-" + id; pane.hidden = true;
      pane.innerHTML = '<p class="hint">' + esc(blurb || "") + " Hover over (or tap) a region on the map or in the list for the details, or click it for its full profile.</p>" +
        '<div id="' + id + '-body"></div>';
      after.parentNode.insertBefore(pane, after);
    }
    return $(id + "-body");
  }

  var GO = '<span class="go">Click for full history →</span>';
  // Five steps far enough apart to tell apart on a projector. The old two lightest were nearly identical,
  // and the lightest looked like "no data" rather than "low value".
  var RAMP = ["#c3dcef", "#8ebcdf", "#5c9bcb", "#2e7ab4", "#0a4f86"];

  // cfg.modes: [{id, label}], cfg.initial, cfg.group (aria label for the switch), cfg.mapLabel(mode),
  // cfg.hash(mode): the fragment to carry through to the region page, so the reader lands on the same measure,
  // cfg.build(mode) -> { rows: [{name, v, val, tip, aria}], fmt(v), nat (a dashed national marker, or null), note }
  function regionView(host, geo, cfg) {
    var mode = cfg.initial;

    function draw() {
      var b = cfg.build(mode);
      var rows = b.rows.slice().sort(function (x, y) { return y.v - x.v; });
      var vals = rows.map(function (i) { return i.v; });
      var vmin = Math.min.apply(null, vals), vmax = Math.max.apply(null, vals);
      var max = Math.max(vmax, b.nat || 0) * 1.08;
      var nat = b.nat == null ? null : b.nat / max * 100;
      var shade = function (v) { return RAMP[Math.min(RAMP.length - 1, Math.floor((v - vmin) / ((vmax - vmin) || 1) * RAMP.length))]; };
      var byName = {};
      rows.forEach(function (i) { byName[i.name] = i; });

      var map = "";
      if (geo) {
        map = '<div class="rmap"><svg viewBox="0 0 ' + geo.width + " " + geo.height + '" role="group" aria-label="' + esc(cfg.mapLabel(mode)) + '">' +
          Object.keys(geo.regions).map(function (n) {
            if (!byName[n]) return '<path class="rpath nodata" d="' + geo.regions[n] + '" fill="#e3e3e3"><title>' + esc(n + ": no figure published") + "</title></path>";
            return '<path class="rpath" data-r="' + esc(n) + '" d="' + geo.regions[n] + '" fill="' + shade(byName[n].v) +
              '" tabindex="0" role="link" aria-label="' + esc(byName[n].aria + ". Open the " + n + " page") + '"/>';
          }).join("") + '</svg><div class="maptip" role="tooltip"></div>' +
          '<div class="rlegend"><span>' + esc(b.fmt(vmin)) + '</span><span class="ramp">' +
          RAMP.map(function (c) { return '<i style="background:' + c + '"></i>'; }).join("") + '</span><span>' + esc(b.fmt(vmax)) + "</span></div></div>";
      }

      function rlink(n) { return rurl(n) + (cfg.hash ? cfg.hash(mode) : ""); }

      host.innerHTML =
        '<div class="seg" role="group" aria-label="' + esc(cfg.group) + '">' +
          cfg.modes.map(function (m) {
            return '<button type="button" data-m="' + esc(m.id) + '" aria-pressed="' + (m.id === mode) + '">' + esc(m.label) + "</button>";
          }).join("") + "</div>" +
        // What the bars are measured against. Without this the longest bar stops short of the end of its track
        // with no stated maximum, and the dashed New Zealand marker has no key anywhere near it.
        '<p class="rnote">' + b.note + "</p>" +
        '<p class="rscale">Bars run from zero to ' + esc(b.fmt(max)) +
          (b.nat == null ? "" : '. <span class="rnatkey" aria-hidden="true"></span> marks New Zealand overall.') + "</p>" +
        '<div class="rwrap' + (geo ? " withmap" : "") + '">' + map +
        '<div class="rlist">' + rows.map(function (i) {
          return '<div class="rrow" data-r="' + esc(i.name) + '">' +
            '<span class="rname"><a href="' + esc(rlink(i.name)) + '">' + esc(i.name) + "</a></span>" +
            '<span class="rtrack"><span class="rbar" style="width:' + Math.max(0, i.v / max * 100).toFixed(1) + '%"></span>' +
              (nat == null ? "" : '<span class="rnat" style="left:' + nat.toFixed(1) + '%"></span>') + "</span>" +
            '<span class="rval">' + esc(i.val) + "</span>" +
            '<div class="rtip" role="tooltip">' + i.tip + GO + "</div>" +
            "</div>";
        }).join("") + "</div></div>";

      // Hovering or focusing a region on the map or in the list highlights both.
      var mapEl = host.querySelector(".rmap"), mtip = host.querySelector(".maptip");
      function light(name) {
        [].forEach.call(host.querySelectorAll("[data-r]"), function (el) {
          el.classList.toggle("on", name !== null && el.getAttribute("data-r") === name);
        });
      }
      var hideT = null, tipName = null;
      function hideTip() { clearTimeout(hideT); hideT = setTimeout(function () { if (mtip) mtip.className = "maptip"; light(null); }, 250); }
      if (mtip) {
        mtip.addEventListener("pointerenter", function () { clearTimeout(hideT); if (tipName) light(tipName); });
        mtip.addEventListener("pointerleave", hideTip);
        mtip.addEventListener("click", function () { if (tipName) location.href = rlink(tipName); });
      }
      function place(name, x, y) {
        if (!mtip) return;
        clearTimeout(hideT); tipName = name;
        var it = byName[name];
        if (!it) { mtip.className = "maptip"; return; }
        var bx = mapEl.getBoundingClientRect();
        mtip.innerHTML = it.tip + GO;
        mtip.style.left = Math.min(Math.max(x - bx.left, 90), bx.width - 90) + "px";
        mtip.style.top = (y - bx.top - 4) + "px";
        mtip.className = "maptip on";
      }
      host.querySelectorAll("[data-r]").forEach(function (el) {
        var name = el.getAttribute("data-r"), isPath = el.classList.contains("rpath");
        el.addEventListener("pointerenter", function (e) { light(name); if (isPath) place(name, e.clientX, e.clientY); });
        el.addEventListener("pointermove", function (e) { if (isPath) place(name, e.clientX, e.clientY); });
        el.addEventListener("pointerleave", function () { if (isPath) hideTip(); else light(null); });
        el.addEventListener(isPath ? "focus" : "focusin", function () {
          light(name);
          if (isPath) { var r = el.getBoundingClientRect(); place(name, r.left + r.width / 2, r.top + r.height / 2); }
        });
        el.addEventListener(isPath ? "blur" : "focusout", function () { light(null); if (mtip) mtip.className = "maptip"; });
        // Click or press Enter to open the region's own page.
        el.addEventListener("click", function (e) { if (!e.target.closest("a")) location.href = rlink(name); });
        if (isPath) el.addEventListener("keydown", function (e) {
          if (e.key === "Enter" || e.key === " ") { e.preventDefault(); location.href = rlink(name); }
        });
      });
    }

    host.addEventListener("click", function (e) {
      var btn = e.target.closest("button[data-m]");
      if (!btn || btn.getAttribute("data-m") === mode) return;
      mode = btn.getAttribute("data-m");
      draw();
      var again = host.querySelector('button[data-m="' + mode + '"]');
      if (again) again.focus();
    });
    draw();
  }

  // ---- earnings by region ----------------------------------------------------

  function renderRegions(r, host, geo) {
    if (!r) {
      host.innerHTML = '<p class="soon-text">Not connected to official data yet.</p>';
      return;
    }
    var money = function (v, m) {
      return "$" + (m === "hourly" ? Number(v).toFixed(2) : Math.round(v).toLocaleString("en-NZ"));
    };
    var change = function (cur, prev) {
      if (prev == null) return "";
      var p = (cur - prev) / prev * 100;
      return (p > 0 ? "+" : p < 0 ? "−" : "") + Math.abs(p).toFixed(1) + "% on " + r.previous;
    };
    regionView(host, geo, {
      initial: "hourly",
      group: "Earnings measure",
      modes: [{ id: "hourly", label: "Median hourly" }, { id: "weekly", label: "Median weekly" }],
      mapLabel: function (m) { return "Map of median " + m + " earnings by region"; },
      build: function (mode) {
        var key = mode === "hourly" ? "median_hourly" : "median_weekly";
        var unit = mode === "hourly" ? " per hour" : " per week";
        return {
          fmt: function (v) { return money(v, mode); },
          nat: r.national[key],
          rows: r.items.map(function (i) {
            var ch = change(i[key], i["prev_" + key]);
            return { name: i.name, v: i[key], val: money(i[key], mode), aria: i.name + ": " + money(i[key], mode) + unit,
              tip: "<span>" + esc(i.name) + " · " + esc(r.periodLabel) + "</span><strong>" + esc(money(i[key], mode) + unit) + "</strong>" +
                   "<span>" + esc((ch ? ch + " · " : "") + Math.round(i.people * 1000).toLocaleString("en-NZ") + " people") + "</span>" };
          }),
          note: "Median " + mode + " earnings of people in paid employment, " + esc(r.periodLabel) +
            ". Dashed line: New Zealand overall (" + esc(money(r.national[key], mode)) + "). Source: " +
            '<a href="' + esc(r.url) + '">Stats NZ</a>. Survey estimates, so smaller regions can move around from year to year. ' +
            "Earnings from paid employment only: benefits and investment income are not included."
        };
      }
    });
  }

  // ---- population by region (latest base year and Stats NZ projections) -----------

  function renderPopulation(p, host, geo) {
    var n = function (v) { return Math.round(v).toLocaleString("en-NZ"); };
    var pct = function (v) { return (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(1) + "%"; };
    var base = String(p.baseYear), last = String(p.years[p.years.length - 1]);
    var shown = p.years.filter(function (y) { return (y - p.baseYear) % 10 === 0; }).map(String);
    var modes = shown.map(function (y) { return { id: y, label: y }; });   // the note and tooltip say which is the base year
    modes.push({ id: "growth", label: "Growth to " + last });

    regionView(host, geo, {
      initial: base,
      group: "Population year",
      modes: modes,
      mapLabel: function (m) { return m === "growth" ? "Map of projected population growth to " + last + " by region" : "Map of population in " + m + " by region"; },
      build: function (mode) {
        var src = '<a href="' + esc(p.url) + '">Stats NZ</a>';
        var tail = " Source: " + src + ", subnational population projections (" + esc(p.projection.toLowerCase()) + " scenario, base year " + esc(base) +
          "). Projections are not forecasts, and Stats NZ rounds them. " + esc(base) + " is the newest figure in this dataset.";
        if (mode === "growth") {
          var g = function (v) { return (v[last] - v[base]) / v[base] * 100; };
          return {
            fmt: pct,
            nat: g(p.national),
            rows: p.items.map(function (i) {
              var v = g(i.values);
              return { name: i.name, v: v, val: pct(v), aria: i.name + ": " + pct(v) + " by " + last,
                tip: "<span>" + esc(i.name) + " · " + esc(base) + " to " + esc(last) + "</span><strong>" + esc(pct(v)) + "</strong>" +
                     "<span>" + esc(n(i.values[base]) + " → " + n(i.values[last]) + " people") + "</span>" };
            }),
            note: "Projected change in population between " + esc(base) + " and " + esc(last) + ". Dashed line: New Zealand overall (" +
              esc(pct(g(p.national))) + ")." + tail
          };
        }
        var total = p.national[mode], isBase = mode === base;
        return {
          fmt: n,
          nat: null,
          rows: p.items.map(function (i) {
            var v = i.values[mode], d = v - i.values[base];
            var line = (v / total * 100).toFixed(1) + "% of New Zealand" +
              (isBase ? "" : " · " + (d >= 0 ? "+" : "−") + n(Math.abs(d)) + " (" + pct(d / i.values[base] * 100) + ") since " + base);
            return { name: i.name, v: v, val: n(v), aria: i.name + ": " + n(v) + " people in " + mode,
              tip: "<span>" + esc(i.name) + " · " + esc(mode) + (isBase ? " (base year)" : " (projected)") + "</span><strong>" + esc(n(v)) + " people</strong>" +
                   "<span>" + esc(line) + "</span>" };
          }),
          note: (isBase ? "Estimated" : "Projected") + " resident population at 30 June " + esc(mode) + ". New Zealand total: " + esc(n(total)) + "." + tail
        };
      }
    });
  }

  // ---- regional economy: GDP per person, GDP and business units (data/regional_profile.json, built from MBIE's download) ----

  function capFirst(t) { return t ? t.charAt(0).toUpperCase() + t.slice(1) : t; }

  // ---- Regions tabs built from data/regional_metrics.json (Housing, Work and income, Visitors and farming) ----

  function mTxt(m, v) {
    if (v == null) return "–";
    return m.unit === "%" ? Number(v).toFixed(1) + "%" : fmt(v, m.unit);
  }
  // The newest year that has a New Zealand figure and at least six regions.
  function mLast(m, names) {
    for (var i = m.years.length - 1; i >= 0; i--) {
      if (m.national[i] == null) continue;
      if (names.filter(function (n) { return m.regions[n][i] != null; }).length >= 6) return i;
    }
    return -1;
  }
  function mFirst(arr) { for (var i = 0; i < arr.length; i++) if (arr[i] != null) return i; return -1; }
  // Change between two values: points for percentages, plain differences for indices, % otherwise.
  function mChange(m, now, then) {
    if (now == null || then == null) return null;
    var d = now - then, sign = d > 0.0005 ? "+" : d < -0.0005 ? "−" : "", a = Math.abs(d);
    if (m.unit === "%") return sign + a.toFixed(1) + " pp";
    if (m.unit === "ratio") return sign + a.toFixed(2);
    if (m.unit === "dec1") return sign + a.toFixed(1);
    return then ? pctText((now / then - 1) * 100) : null;
  }
  // How a region compares with New Zealand: as a gap in points for rates, otherwise as a percentage.
  // A combined region's "median" is worked out from its councils' medians, so it is not itself a median. Say so by name.
  function mLabel(id, m, name) { return id === "income_median" && /\//.test(name) ? m.label + " (average of council medians)" : m.label; }
  function mVsNz(m, v, nat) {
    if (v == null || nat == null) return null;
    return m.unit === "%" || m.unit === "ratio" || m.unit === "dec1" ? mChange(m, v, nat) : pctText((v / nat - 1) * 100);
  }

  function renderMetricGroup(M, g, host, geo) {
    var ids = Object.keys(M.metrics).filter(function (k) { return M.metrics[k].group === g.id; });
    if (!ids.length) return false;
    var names = Object.keys(M.metrics[ids[0]].regions);
    var gs = mSource(M, g);
    var src = ' Source: <a href="' + esc(gs.url) + '">' + esc(gs.source) + "</a>. " + esc(gs.licence) + ". Regions are combined the same way as the earnings and population data.";
    regionView(host, geo, {
      initial: ids[0],
      group: g.title + " measure",
      modes: ids.map(function (id) { return { id: id, label: M.metrics[id].short || M.metrics[id].label }; }),
      mapLabel: function (id) { return "Map of " + M.metrics[id].label.toLowerCase() + " by region"; },
      hash: function (id) { return "#m-" + id; },
      build: function (id) {
        var m = M.metrics[id], i = mLast(m, names), isSum = m.agg === "sum", yr = m.years[i], nat = m.national[i];
        var first = mFirst(m.national), back = Math.min(5, i - first), then = back > 0 ? m.years[i - back] : null;
        var share = isSum && id !== "intl_visits";
        var missing = names.filter(function (n) { return m.regions[n][i] == null; });
        var rows = names.filter(function (n) { return m.regions[n][i] != null; }).map(function (n) {
          var v = m.regions[n][i], parts = [];
          if (share && nat) parts.push((v / nat * 100).toFixed(1) + "% of New Zealand");
          if (!isSum) { var vs = mVsNz(m, v, nat); if (vs) parts.push(vs + " vs New Zealand"); }
          var c = back > 0 ? mChange(m, v, m.regions[n][i - back]) : null;
          if (c) parts.push(c + " since " + then);
          if (mLabel(id, m, n) !== m.label) parts.push("average of council medians");
          return { name: n, v: v, val: mTxt(m, v), aria: n + ": " + mLabel(id, m, n) + " " + mTxt(m, v),
            tip: "<span>" + esc(n + " · " + mPeriod(m, yr)) + "</span><strong>" + esc(mTxt(m, v)) + "</strong><span>" + esc(parts.join(" · ")) + "</span>" };
        });
        return { fmt: function (v) { return mTxt(m, v); }, nat: isSum ? null : nat, rows: rows,
          note: esc(m.note) + " Latest: " + esc(mPeriod(m, yr)) + "." + (isSum || nat == null ? "" : " Dashed line: New Zealand overall (" + esc(mTxt(m, nat)) + ").") +
            (isSum && nat != null && id !== "intl_visits" ? " New Zealand: " + esc(mTxt(m, nat)) + "." : "") +
            (missing.length ? " No figure is published for " + esc(missing.join(", ")) + " (shown in grey)." : "") +
            (m.agg === "wavg" ? (id === "income_median" ? " For the two regions that combine several councils, the figure is an average of the councils\u2019 medians weighted by population, not a true median."
              : " Regions made up of more than one council are averages of the council figures, weighted by population.") : "") + src };
      }
    });
    return true;
  }

  function renderEconomy(P, host, geo) {
    var gy = P.gdpYears, gk = gy.length - 1, last = gy[gk], by = P.businessYears, bk = by.length - 1, lastB = by[bk];
    var names = Object.keys(P.regions), nz = P.national, X = P.extras || null;
    var pct = function (v) { return pctText(v); };
    var chg = function (a, i, back) { return (a[i] / a[i - back] - 1) * 100; };
    var src = ' Source: <a href="' + esc(P.url) + '">' + esc(P.source) + "</a>. " + esc(P.licence) + ". Dollar figures are in current prices, so they are not adjusted for inflation. " +
      "Regions are combined the same way as the earnings and population data.";
    var rowsFor = function (get, val, line) {
      return names.map(function (n) {
        var v = get(P.regions[n]);
        return { name: n, v: v, val: val(v), aria: n + ": " + val(v),
          tip: "<span>" + esc(n) + "</span><strong>" + esc(val(v)) + "</strong><span>" + esc(line(P.regions[n], v)) + "</span>" };
      });
    };
    regionView(host, geo, {
      initial: "pc",
      group: "Regional economy measure",
      modes: [{ id: "pc", label: "GDP per person (nominal)" }, { id: "g5", label: "Growth, 5 yrs" }, { id: "gdp", label: "Total GDP (nominal)" }, { id: "biz", label: "Business units" }]
        .concat(X ? [{ id: "retail", label: "Retail sales" }, { id: "dwell", label: "New dwellings" }, { id: "mig", label: "Net migration" }] : []),
      mapLabel: function (m) {
        return { pc: "Map of GDP per person by region", g5: "Map of five-year growth in GDP per person by region", gdp: "Map of total nominal GDP by region", biz: "Map of business units by region",
          retail: "Map of retail sales by region", dwell: "Map of new dwelling consents per 10,000 people by region", mig: "Map of net migration by region" }[m];
      },
      build: function (mode) {
        if (mode === "pc") {
          var f = function (v) { return fmt(v, "NZ$"); };
          return { fmt: f, nat: nz.gdpPerCapita[gk],
            rows: rowsFor(function (r) { return r.gdpPerCapita[gk]; }, f, function (r, v) {
              return pctText(v / nz.gdpPerCapita[gk] * 100 - 100) + " vs New Zealand · " + fmt(r.gdp[gk], "NZ$m") + " nominal GDP";
            }),
            note: "Nominal GDP per person, year to March " + esc(last) + ": regional GDP in current prices (nominal, not real GDP) divided by the region's population. Dashed line: New Zealand overall (" + esc(fmt(nz.gdpPerCapita[gk], "NZ$")) + "). " +
              "A high figure can reflect a region with many jobs and few residents, or one with big capital-intensive industries, so it is not the same as household income." + src };
        }
        if (mode === "g5") {
          return { fmt: pct, nat: chg(nz.gdpPerCapita, gk, 5),
            rows: rowsFor(function (r) { return chg(r.gdpPerCapita, gk, 5); }, pct, function (r) { return fmt(r.gdpPerCapita[gk - 5], "NZ$") + " in " + gy[gk - 5] + " → " + fmt(r.gdpPerCapita[gk], "NZ$") + " in " + last; }),
            note: "Change in nominal GDP per person (current prices, so it includes price rises) between the years to March " + esc(gy[gk - 5]) + " and " + esc(last) + ". Dashed line: New Zealand overall (" + esc(pct(chg(nz.gdpPerCapita, gk, 5))) + ")." + src };
        }
        if (mode === "gdp") {
          var g = function (v) { return fmt(v, "NZ$m"); };
          return { fmt: g, nat: null,
            rows: rowsFor(function (r) { return r.gdp[gk]; }, g, function (r, v) { return (v / nz.gdp[gk] * 100).toFixed(1) + "% of New Zealand's " + fmt(nz.gdp[gk], "NZ$m"); }),
            note: "Total regional nominal GDP (current prices, not real GDP), year to March " + esc(last) + ". New Zealand: " + esc(fmt(nz.gdp[gk], "NZ$m")) + "." + src };
        }
        if (mode === "retail") {
          var R = X.retail, rf = function (v) { return fmt(v, "NZ$m"); }, gr = function (o) { return (o.value / o.before - 1) * 100; };
          return { fmt: rf, nat: null,
            rows: names.map(function (n) {
              var o = R.regions[n];
              return { name: n, v: o.value, val: rf(o.value), aria: n + ": " + rf(o.value) + " of retail sales",
                tip: "<span>" + esc(n) + " · year to " + esc(R.yearEnd + " " + R.year) + "</span><strong>" + esc(rf(o.value)) + "</strong><span>" +
                  esc((o.value / R.national.value * 100).toFixed(1) + "% of New Zealand · " + pct(gr(o)) + " since " + (R.year - R.back) + " (New Zealand " + pct(gr(R.national)) + ")") + "</span>" };
            }),
            note: "Retail sales, year to " + esc(R.yearEnd + " " + R.year) + ", in current prices (not adjusted for inflation). New Zealand: " + esc(rf(R.national.value)) + ". The regions add up to a little less than that because some sales are not assigned to a region." + src };
        }
        if (mode === "dwell") {
          var D = X.dwellings, df = function (v) { return Math.round(v).toLocaleString("en-NZ"); };
          return { fmt: df, nat: D.national.value,
            rows: names.map(function (n) {
              var o = D.regions[n];
              return { name: n, v: o.value, val: df(o.value), aria: n + ": " + df(o.value) + " new dwelling consents per 10,000 people",
                tip: "<span>" + esc(n) + " · year to " + esc(D.yearEnd + " " + D.year) + "</span><strong>" + esc(df(o.value) + " per 10,000 people") + "</strong><span>" +
                  esc("Year earlier: " + df(o.before) + " (New Zealand " + df(D.national.value) + ")") + "</span>" };
            }),
            note: "Building consents for new dwellings per 10,000 residents, year to " + esc(D.yearEnd + " " + D.year) + ". Dashed line: New Zealand overall (" + esc(df(D.national.value)) + "). " +
              "Stats NZ rounds this to a whole number, and consents are approvals, not completed homes." + src };
        }
        if (mode === "mig") {
          var M = X.migration, nf = function (v) { return (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(Math.round(v)).toLocaleString("en-NZ"); };
          return { fmt: nf, nat: null,
            rows: names.map(function (n) {
              var o = M.regions[n], tot = o.international + o.internal;
              return { name: n, v: tot, val: nf(tot), aria: n + ": net migration " + nf(tot) + " people",
                tip: "<span>" + esc(n) + " · year to " + esc(M.yearEnd + " " + M.year) + "</span><strong>" + esc(nf(tot) + " people") + "</strong><span>" +
                  esc("From overseas " + nf(o.international) + " · from other regions " + nf(o.internal) + " · " + nf(tot / o.population * 1000) + " per 1,000 residents") + "</span>" };
            }),
            note: "Net migration into each region, year to " + esc(M.yearEnd + " " + M.year) + ": people arriving from overseas (permanent and long-term) plus the net number moving in from other regions, rounded by Stats NZ. " +
              "Bars show gains only; a region with a net loss has an empty bar and a minus sign." + src };
        }
        var u = function (v) { return fmt(v, "units"); };
        return { fmt: u, nat: null,
          rows: rowsFor(function (r) { return r.businesses[bk]; }, u, function (r, v) { return (v / nz.businesses[bk] * 100).toFixed(1) + "% of New Zealand · " + pct(chg(r.businesses, bk, 5)) + " in 5 years (New Zealand " + pct(chg(nz.businesses, bk, 5)) + ")"; }),
          note: "Business units (Stats NZ business demography), February " + esc(lastB) + ". New Zealand: " + esc(u(nz.businesses[bk])) + "." + src };
      }
    });
  }

  // ---- Regions section tabs (Economy, Earnings, Population) ----------------------

  function setupRegionTabs(tabs) {
    var bar = $("rtabs");
    if (!bar) return;
    var panes = {};
    tabs.forEach(function (t) { panes[t[0]] = $("pane-" + t[0]); });
    bar.innerHTML = tabs.map(function (t) { return '<button type="button" data-t="' + t[0] + '" aria-pressed="false">' + esc(t[1]) + "</button>"; }).join("");
    var show = function (id, scroll) {
      if (!panes[id] || !tabs.some(function (t) { return t[0] === id; })) return false;
      Object.keys(panes).forEach(function (k) { panes[k].hidden = k !== id; });
      [].forEach.call(bar.querySelectorAll("button"), function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-t") === id)); });
      charts.forEach(function (f) { f(); });
      if (scroll) $("regions").scrollIntoView();
      return true;
    };
    bar.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-t]");
      if (b) show(b.getAttribute("data-t"));
    });
    var fromHash = function () {
      var h = location.hash.replace("#", "");
      if (h === "regions") return;                  // leave the browser's own scroll alone
      show(h, true);                                 // #economy, #earnings or #population (old links keep working)
    };
    show(tabs[0][0]);
    window.addEventListener("hashchange", fromHash);
    if (tabs.some(function (t) { return "#" + t[0] === location.hash; })) fromHash();
  }

  // ---- trend sections -----------------------------------------------------------

  var showTrendGroup = function () {};

  function renderTrends(data) {
    var by = {}, used = {}, grid = $("grid");
    data.indicators.forEach(function (ind) { by[ind.id] = ind; });
    var groups = GROUPS.map(function (g) {
      return { id: g.id, title: g.title, inds: g.ids.filter(function (id) { return by[id]; }).map(function (id) { used[id] = 1; return by[id]; }) };
    });
    var rest = data.indicators.filter(function (i) { return !used[i.id]; });
    if (rest.length) groups.push({ id: "more", title: "More", inds: rest });
    groups = groups.filter(function (g) { return g.inds.length; });

    if ($("jump")) {
      $("jump").className = "seg jumpseg";
      $("jump").innerHTML = groups.map(function (g, i) { return '<button type="button" data-g="' + g.id + '" aria-pressed="' + (i === 0) + '">' + esc(g.title) + "</button>"; }).join("") +
        '<button type="button" data-g="all" aria-pressed="false">All</button>';
    }
    groups.forEach(function (g) {
      var sec = document.createElement("section");
      sec.className = "tgroup";
      sec.id = "g-" + g.id;
      var topic = GROUP_TOPIC[g.id];
      sec.innerHTML = '<h3 class="group-title">' + esc(g.title) +
        (topic ? ' <a class="topiclink" href="/' + esc(topic[0]) + '">Read about ' +
          esc(g.title.charAt(0).toLowerCase() + g.title.slice(1)) + '<span class="sr-only"> \u2014 ' + esc(topic[1]) + '</span></a>' : "") +
        '</h3><div class="grid"></div>';
      var gg = sec.querySelector(".grid");
      g.inds.forEach(function (ind) {
        var card = trendCard(ind, 4);
        card.setAttribute("data-find", (ind.name + " " + ((CFG[ind.id] || {}).label || "") + " " + g.title + " " + (ind.source || "")).toLowerCase());
        gg.appendChild(card);
        var host = card.querySelector(".chart-host");
        if (host) {
          mountChart(host, ind);
        }
      });
      sec.hidden = g !== groups[0];
      grid.appendChild(sec);
    });
    if ($("jump")) {
      var showGroup = function (id) {
        [].forEach.call($("jump").querySelectorAll("button"), function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-g") === id)); });
        [].forEach.call(grid.querySelectorAll(".tgroup"), function (sec) { sec.hidden = !(id === "all" || sec.id === "g-" + id); });
        charts.forEach(function (f) { f(); });   // charts drawn while hidden have no width yet
      };
      $("jump").addEventListener("click", function (e) {
        var b = e.target.closest("button[data-g]");
        if (b) {
          if ($("find")) { $("find").value = ""; applyFind(); }
          showGroup(b.getAttribute("data-g"));
          try { history.replaceState(null, "", "#trends-" + b.getAttribute("data-g")); } catch (x) {}   // so the chosen group can be shared
        }
      });
      showTrendGroup = showGroup;
      var wantG = /^#trends-(.+)$/.exec(location.hash);
      if (wantG && $("jump").querySelector('button[data-g="' + wantG[1] + '"]')) {
        showGroup(wantG[1]);
        setTimeout(function () { var t = $("trends"); if (t) t.scrollIntoView(); }, 50);
      }

      // A search box: type part of a name (rent, migration, hardship) and only the matching charts stay.
      var box = document.createElement("div");
      box.className = "finder";
      box.innerHTML = '<label for="find">Find an indicator</label><input id="find" type="search" placeholder="for example rent, wages or migration" autocomplete="off">' +
        '<p class="found" id="found" role="status" aria-live="polite"></p>';
      $("jump").parentNode.insertBefore(box, $("jump"));
      var applyFind = function () {
        var q = $("find").value.trim().toLowerCase(), words = q.split(/\s+/).filter(Boolean), n = 0;
        // A short word has to start a word, or "rent" also finds "current account".
        var has = function (card, w) {
          var t = " " + card.getAttribute("data-find").replace(/[^a-z0-9%\u0101-\u016b]+/g, " ");
          return t.indexOf(w.length < 5 ? " " + w : w) >= 0;
        };
        // The output gap section sits outside the Trends grid, so search has to reach into it too.
        var pot = $("potential"), potCards = pot ? pot.querySelectorAll(".card[data-find]") : [];
        [].forEach.call(potCards, function (card) {
          card.hidden = !!q && !words.every(function (w) { return has(card, w); });
          if (q && !card.hidden) n++;
        });
        if (pot && q) pot.hidden = ![].some.call(potCards, function (c) { return !c.hidden; });
        else if (pot) pot.hidden = !potCards.length;
        [].forEach.call(grid.querySelectorAll(".card[data-find]"), function (card) {
          var hit = words.every(function (w) { return has(card, w); });
          card.hidden = !!q && !hit;
          if (q && hit) n++;
        });
        if (q) {
          // A search looks across every group, so the group tabs no longer describe what is on screen. Dimming
          // them and saying so is clearer than leaving a row of tabs that all look unselected and inert.
          [].forEach.call($("jump").querySelectorAll("button"), function (b) { b.setAttribute("aria-pressed", "false"); });
          $("jump").classList.add("filtering");
          [].forEach.call(grid.querySelectorAll(".tgroup"), function (sec) { sec.hidden = !sec.querySelector(".card:not([hidden])"); });
          $("found").textContent = n
            ? n + (n === 1 ? " indicator matches" : " indicators match") + ", across all groups"
            : "Nothing matches. Try a shorter word.";
          charts.forEach(function (f) { f(); });
        } else {
          $("found").textContent = "";
          $("jump").classList.remove("filtering");
          showGroup(groups[0].id);
        }
      };
      $("find").addEventListener("input", applyFind);
    }
  }

  // Hide range buttons that would show the same as "Show all" because no chart has that much history.
  function trimRange(box, inds) {
    var span = 0;
    inds.forEach(function (i) {
      if (i.placeholder || !i.series || i.series.length < 2) return;
      var a = new Date(i.series[0].date), b = new Date(i.series[i.series.length - 1].date);
      span = Math.max(span, (b - a) / (365.25 * 86400000));
    });
    [].forEach.call(box.querySelectorAll("button[data-y]"), function (b) {
      var y = parseInt(b.getAttribute("data-y"), 10);
      b.hidden = y > 0 && span > 0 && y >= span;
    });
    markRange(box);
  }

  // Press the button that matches the current range; if it is hidden (the data is shorter), press "Show all".
  function markRange(box) {
    // If the requested window has no button (a short series hides 10Y), the chart really is showing everything,
    // so say so in the state as well as in the highlight.
    var hit = null;
    [].forEach.call(box.querySelectorAll("button[data-y]"), function (b) {
      if (!b.hidden && parseInt(b.getAttribute("data-y"), 10) === rangeYears) hit = b;
    });
    if (!hit) { hit = box.querySelector('button[data-y="0"]'); rangeYears = 0; }
    [].forEach.call(box.querySelectorAll("button"), function (x) { x.setAttribute("aria-pressed", String(x === hit)); });
  }

  function setupRange(data) {
    var box = $("range");
    if (!box) return;
    if (data && data.indicators) {
      var want = pageIndicatorId();   // an indicator page only counts its own series
      trimRange(box, want ? data.indicators.filter(function (i) { return i.id === want; }) : data.indicators);
    }
    markRange(box);
    box.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-y]");
      if (!b) return;
      rangeYears = parseInt(b.getAttribute("data-y"), 10);
      [].forEach.call(box.querySelectorAll("button"), function (x) {
        x.setAttribute("aria-pressed", String(x === b));
      });
      charts.forEach(function (f) { f(); });
    });
  }

  // ---- indicator detail page (indicator.html?id=cpi) ----------------------------

  // The latest point on or before the same date a year earlier.
  function yearAgo(s) {
    var last = s[s.length - 1].date, cut = (parseInt(last.slice(0, 4), 10) - 1) + last.slice(4), base = null;
    s.forEach(function (p) { if (p.date <= cut) base = p; });
    return base;
  }

  function chgHtml(d) {
    return d ? '<span class="chg ' + d.dir + '">' + esc(d.text) + "</span>" : "–";
  }

  // Which indicator this page is for: the ?id= on indicator.html, or the meta tag the nightly job writes into a
  // pre-rendered page such as /unemployment-rate.html (scripts/prerender.py).
  // indicator.html and region.html ship without a canonical (one file serves many pages), so make one when needed.
  // A pre-built page was given its title by the build, worded for search results, so it is left alone. The
  // shells (indicator.html, region.html) serve any name and still need one written.
  function setTitle(metaName, key, title) {
    var m = document.querySelector('meta[name="' + metaName + '"]');
    if (!m || m.getAttribute("content") !== key) document.title = title;
  }

  function setCanonical(href) {
    var l = document.querySelector('link[rel="canonical"]');
    if (!l) { l = document.createElement("link"); l.rel = "canonical"; document.head.appendChild(l); }
    l.href = href;
  }

  // Ids that have been replaced, so links shared before still arrive somewhere.
  var OLD_IDS = { m_neet: "neet", m_underutilisation: "underutilisation" };
  function pageIndicatorId() {
    var q = new URLSearchParams(location.search).get("id");
    if (q) return OLD_IDS.hasOwnProperty(q) ? OLD_IDS[q] : q;
    var m = document.querySelector('meta[name="nzv-id"]');
    return m ? m.getAttribute("content") : null;
  }

  function renderDetail(data) {
    var root = $("detail"), id = pageIndicatorId();
    var ind = data.indicators.filter(function (i) { return i.id === id; })[0];
    if (!ind) {
      root.innerHTML = '<p class="crumb"><a href="/">← Dashboard</a></p><h1>Indicator not found</h1>' +
        '<p>There is no indicator called "' + esc(id || "") + '". <a href="/#key-indicators">See all indicators</a>.</p>';
      return;
    }
    var c = CFG[ind.id] || { label: ind.name, tip: "" }, notes = NOTES[ind.id] || [c.tip || "", ""];
    setTitle("nzv-id", ind.id, ind.name + " | NZ Vitals");
    // Each indicator is its own page, so give it its own canonical URL.
    if (SLUGS[ind.id]) setCanonical(absUrl(indHref(ind.id)));

    var linked = data.indicators.filter(function (i) { return !i.placeholder; });
    var pos = linked.indexOf(ind), prev = pos > 0 ? linked[pos - 1] : null, next = pos >= 0 && pos < linked.length - 1 ? linked[pos + 1] : null;
    var pn = '<nav class="pn" aria-label="Other indicators">' +
      (prev ? '<a href="' + esc(indHref(prev.id)) + '">← ' + esc((CFG[prev.id] || {}).label || prev.name) + "</a>" : "<span></span>") +
      (next ? '<a href="' + esc(indHref(next.id)) + '">' + esc((CFG[next.id] || {}).label || next.name) + " →</a>" : "<span></span>") + "</nav>";

    // The pre-built breadcrumb also links up to the topic page, so it is carried over.
    var built = root.querySelector(".crumb");
    var head = (built ? built.outerHTML : '<p class="crumb"><a href="/">← Dashboard</a></p>') +
      "<h1>" + esc(ind.name) + ' <span class="tag">' + esc(ind.frequency) + "</span>" + ownTag(ind.id) + "</h1>";
    var about = '<section class="about-ind"><h2 class="section-title">What it measures</h2><p>' + esc(notes[0]) + "</p>" +
      '<h2 class="section-title">Why it matters</h2><p>' + esc(notes[1]) + "</p></section>";
    var src = '<p class="source">' + (ind.placeholder ? "Planned source: " : "Source: ") + '<a href="' + esc(ind.url) + '">' + esc(ind.source) + "</a> · " + esc(ind.frequency) + termsHtml(ind) + "</p>";

    if (ind.placeholder) {
      root.innerHTML = head + '<p class="soon-text">Not connected to official data yet.</p>' + about + src + pn;
      return;
    }

    var s = ind.series, last = latest(ind), step = c.step;
    var dPrev = deltaVs(ind, s[s.length - 2], "prev"), ya = yearAgo(s), dYear = ya ? deltaVs(ind, ya, "prev") : null, cx = context(ind);
    var move = rateMove(ind);
    var heroMeta = move
      ? "In effect from " + esc(fmtDate(move.since)) + " · " + chgHtml(move.change) + " from " + esc(fmtI(move.from, ind))
      : esc(fmtDate(last)) + (dPrev ? " · " + chgHtml(dPrev) + " " + esc(prevLabel(ind)) : "");
    // On an annual series the previous reading is a year ago, so the two change cards would be identical.
    var annual = /^(annual|year)/i.test(String(ind.frequency || ""));
    src = src.replace(/<\/p>$/, " · Latest reading: " + esc(fmtDate(last)) + (data.updated ? " · Site data refreshed " + esc(isoToText(data.updated)) : "") + "</p>");
    root.innerHTML = head +
      '<div class="hero"><div class="big">' + esc(fmtI(last.value, ind)) + (c.suffix ? " <small>" + esc(c.suffix) + "</small>" : "") + "</div>" +
        '<div class="hero-meta">' + heroMeta + "</div></div>" +
      '<p class="lede">' + esc(caption(ind)) + "</p>" +
      (cx ? '<p class="context">' + esc(cx.sentence) + "</p>" : "") + staleNote(ind) +
      (upcoming(ind.id).length ? '<p class="context">Next release: ' + esc(releaseWhen(upcoming(ind.id)[0])) +
        (inDays(upcoming(ind.id)[0]) ? " (" + esc(inDays(upcoming(ind.id)[0])) + ")" : "") + " · " + esc(upcoming(ind.id)[0].name) + ".</p>" : "") +
      '<div class="trend-bar"><p class="hint">Hover over (or tap) the chart to see the values. On charts that show a level, you can also measure the change between two dates: drag across, tap the two points, or tab to the chart and hold Shift with the arrow keys. Grey bands mark recessions (two or more quarters in a row of falling real GDP).</p>' +
        '<div class="seg" id="range" role="group" aria-label="Chart time range">' +
          '<button type="button" data-y="1" aria-pressed="false">1Y</button>' +
          '<button type="button" data-y="3" aria-pressed="false">3Y</button>' +
          '<button type="button" data-y="5" aria-pressed="false">5Y</button>' +
          '<button type="button" data-y="10" aria-pressed="false">10Y</button>' +
          '<button type="button" data-y="0" aria-pressed="true">Show all</button></div></div>' +
      '<article class="card bigchart">' + ctitle(ind.name, unitSuffix(ind).replace(/^ /, ""), 2) + '<div class="chart-host" data-h="340"></div></article>' + src +
      '<div class="stats" id="stats"></div>' +
      about +
      paceHtml(ind) +
      revisionsHtml(ind) +
      citeHtml(ind, data) +
      '<details class="datasec"><summary>Data table and downloads</summary><div class="data-actions"><button type="button" class="btn" id="csv">Download CSV</button>' +
        // The build writes a JSON file for each series in data.json; the MBIE ones are put together in the browser and have none.
        (/^m_/.test(ind.id) ? "" : '<a class="linkbtn" href="data/series/' + encodeURIComponent(ind.id) + '.json" aria-label="JSON file for ' + esc(ind.name) + '">JSON</a>') +
        '<button type="button" class="btn" id="more"></button></div><div id="dtable"></div></details>' + pn;

    mountChart(root.querySelector(".chart-host"), ind);
    markScrollers(root);
    if (JOBS.indexOf(ind.id) >= 0) {
      var mm = minisFor(ind.id, data.indicators), st = $("stats");
      if (mm && st) st.parentNode.insertBefore(mm, st.nextSibling);
    }

    // Stats for the chosen time range
    function stats() {
      var w = windowed(ind, step).filter(function (p) { return !p.synthetic; }), hi = w[0], lo = w[0];
      w.forEach(function (p) { if (p.value > hi.value) hi = p; if (p.value < lo.value) lo = p; });
      var span = rangeYears ? "last " + (rangeYears === 1 ? "year" : rangeYears + " years") : "all data";
      var box = function (label, big, small) {
        return '<div class="stat"><span class="label">' + esc(label) + "</span><b>" + big + "</b><small>" + esc(small || "") + "</small></div>";
      };
      $("stats").innerHTML =
        box("Latest", esc(fmtI(last.value, ind)), fmtDate(last)) +
        (move ? box("Last change", chgHtml(move.change), "from " + fmtI(move.from, ind) + ", in effect from " + fmtDate(move.since))
          : box("Change on previous", chgHtml(dPrev), s.length > 1 ? "from " + fmtI(s[s.length - 2].value, ind) + " " + whenText(s[s.length - 2]) : "")) +
        (annual ? "" : box("Change on a year ago", chgHtml(dYear), ya ? "from " + fmtI(ya.value, ind) + " " + whenText(ya) : "")) +
        box("Highest (" + span + ")", esc(fmtI(hi.value, ind)), fmtDate(hi)) +
        box("Lowest (" + span + ")", esc(fmtI(lo.value, ind)), fmtDate(lo)) +
        (function () {
          // Where there is a target band, "about usual" can sit beside a rate that is outside it.
          var u = c.band ? null : unusual(ind);
          if (!u) return "";
          return box("Against its own record", esc(u.how),
            (u.z >= 0 ? "+" : "\u2212") + Math.abs(u.z).toFixed(1) + " SD from the "
            + (u.years >= 2 ? u.years + "-year" : "full") + " average of " + fmtI(u.mean, ind));
        })();
    }
    stats();
    charts.push(stats);

    // Data table (newest first) and CSV
    var all = false;
    // The chart's second line gets its own column, so its figures can be read and quoted too.
    var other = null, nameA = "Value", nameB = "";
    if (ind.compare) {
      other = {};
      ind.compare.series.forEach(function (p) { other[p.date] = p.value; });
      nameA = c.legend || ind.name;
      nameB = c.legendB || ind.compare.name;
    }
    function table() {
      var idx = s.map(function (_, k) { return k; }).reverse();
      if (!all) idx = idx.slice(0, 12);
      $("dtable").innerHTML = '<div class="tablewrap"><table class="dtable"><caption class="sr-only">' + esc(ind.name) + '</caption><thead><tr><th scope="col">Period</th><th scope="col" class="num">' + esc(nameA) + "</th>" +
        (other ? '<th scope="col" class="num">' + esc(nameB) + "</th>" : "") + '<th scope="col" class="num">Change on previous</th></tr></thead><tbody>' +
        idx.map(function (k) {
          var d = k > 0 ? deltaVs({ id: ind.id, unit: ind.unit, series: [s[k]] }, s[k - 1], "prev") : null;
          return "<tr><td>" + esc(fmtDate(s[k])) + '</td><td class="num">' + esc(fmtI(s[k].value, ind)) + '</td><td class="num">' +
            (other ? (other[s[k].date] != null ? esc(fmtI(other[s[k].date], ind)) : "–") + '</td><td class="num">' : "") + chgHtml(d) + "</td></tr>";
        }).join("") + "</tbody></table></div>";
      markScrollers($("dtable"));
      $("more").textContent = all ? "Show latest 12" : "Show all " + s.length;
      $("more").hidden = s.length <= 12;
    }
    table();
    $("more").addEventListener("click", function () { all = !all; table(); });
    var cc = $("citecopy");
    if (cc) cc.addEventListener("click", function () {
      var t = $("citetext").textContent;
      var done = function () { cc.textContent = "Copied"; setTimeout(function () { cc.textContent = "Copy citation"; }, 2500); };
      copyText(t, done);
    });

    $("csv").addEventListener("click", function () {
      // The first three columns keep their names, so spreadsheets already built on them still work.
      var rows = ["date,period,value" + (other ? ',"' + nameB.replace(/"/g, '""') + '"' : "")].concat(s.map(function (p) {
        return [p.date, '"' + fmtDate(p) + '"', p.value].concat(other ? [other[p.date] != null ? other[p.date] : ""] : []).join(",");
      }));
      var a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([rows.join("\n") + "\n"], { type: "text/csv" }));
      a.download = "nz-vitals-" + ind.id + ".csv";
      document.body.appendChild(a); a.click(); a.remove();
    });
  }

  // A pre-built page already holds the figures and the explanation, so a failed download adds one line under
  // the heading rather than replacing them. A shell with no heading has nothing to keep.
  function loadFailed(root, err) {
    var msg = '<p class="status">Could not load data (' + esc(err.message) + ").</p>";
    var loading = root.querySelector(".status");
    if (loading) loading.remove();
    var h = root.querySelector("h1");
    if (h) h.insertAdjacentHTML("afterend", msg); else root.innerHTML = msg;
  }

  // An optional part of a page: if its data is unusable, only that part goes.
  function optional(sectionId, draw) {
    try { draw(); } catch (e) {
      if (window.console) console.warn("Skipped " + sectionId + ": " + e.message);
      if ($(sectionId)) $(sectionId).hidden = true;
    }
  }

  function fetchData() {
    return fetch("data/data.json", { cache: "no-cache" }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json().then(retire);
    });
  }

  // The files are asked for together: one after another, each waited a full round trip for the last.
  function startDetail() {
    rangeYears = 10;  // detail pages open on the last ten years
    Promise.all([fetchData(), loadMetrics(), loadNotes(), loadRevisions(), loadReleases()])
      .then(function (res) {
        var data = res[0];
        try { addMbie(data, res[1]); } catch (e) { /* the national series still draw */ }
        findRecessions(data); renderDetail(data); setupRange(data);
        showRefreshed(data);
      })
      .catch(function (err) { loadFailed($("detail"), err); });
  }

  // ---- region page (region.html?r=Auckland) ---------------------------------------

  // A region's own pre-rendered page. Must match region_slug() in scripts/prerender.py.
  function rurl(name) { return "/" + String(name).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") + "-economy"; }
  function pageRegionName() {
    var q = new URLSearchParams(location.search).get("r");
    if (q) return q.replace("Manawatu-", "Manawat\u016b-");   // links shared before the macron was added
    var m = document.querySelector('meta[name="nzv-region"]');
    return m ? m.getAttribute("content") : null;
  }
  function ordinal(n) {
    var v = n % 100;
    return n + ((v >= 11 && v <= 13) ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th"));
  }
  function pctText(v, dp) { return (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(dp == null ? 1 : dp) + "%"; }
  function pctHtml(v) { return '<span class="chg ' + (v > 0.05 ? "up" : v < -0.05 ? "down" : "flat") + '">' + esc(pctText(v)) + "</span>"; }

  function renderRegion(data, prof, M) {
    var root = $("rpage"), name = pageRegionName();
    var R = data.regions, items = R && R.items ? R.items : [];
    var it = items.filter(function (i) { return i.name === name; })[0];
    if (!it || !R.history || !R.history.regions[name]) {
      root.innerHTML = '<p class="crumb"><a href="/">← Dashboard</a></p><h1>Region not found</h1>' +
        '<p>There is no region called "' + esc(name || "") + '". <a href="/#regions">See all regions</a>.</p>';
      return;
    }
    var nat = R.national, H = R.history, hr = H.regions[name], hn = H.regions["New Zealand"], years = H.years;
    setTitle("nzv-region", name, name + " | NZ Vitals");
    setCanonical(absUrl(rurl(name)));

    // ---- numbers -------------------------------------------------------------
    var rank = function (key, list, getter) {
      return 1 + list.filter(function (o) { return getter(o) > getter(list.filter(function (x) { return x.name === name; })[0]); }).length;
    };
    var gap = function (a, b) { return (a / b - 1) * 100; };
    var k = years.length - 1;                                   // newest year
    var at = function (arr, back) { return arr[k - back]; };
    var growth = function (arr, back) { var a = at(arr, back), b = arr[k]; return a != null && b != null ? (b / a - 1) * 100 : null; };
    var hourlyGap = gap(it.median_hourly, nat.median_hourly), weeklyGap = gap(it.median_weekly, nat.median_weekly);
    var rankH = rank("median_hourly", items, function (o) { return o.median_hourly; });
    var g1 = growth(hr.median_hourly, 1), g1n = growth(hn.median_hourly, 1), g5 = growth(hr.median_hourly, 5), g5n = growth(hn.median_hourly, 5);
    var peopleShare = it.people / nat.people * 100;

    var P = data.population, pi = P ? P.items.filter(function (i) { return i.name === name; })[0] : null, pBase = null, pLast = null, pGrowth = null, pGrowthN = null, pRank = null, pShare = null;
    if (pi) {
      var by0 = String(P.baseYear), by1 = String(P.years[P.years.length - 1]);
      pBase = pi.values[by0]; pLast = pi.values[by1];
      pGrowth = (pLast / pBase - 1) * 100; pGrowthN = (P.national[by1] / P.national[by0] - 1) * 100;
      pShare = pBase / P.national[by0] * 100;
      pRank = 1 + P.items.filter(function (o) { return o.values[by0] > pBase; }).length;
    }

    // ---- headline and a plain-English summary -------------------------------------
    var rel = Math.abs(hourlyGap) < 0.05 ? "the same as" : pctText(Math.abs(hourlyGap)).replace(/^[+−]/, "") + (hourlyGap > 0 ? " above" : " below");
    var rk = rankH === 1 ? "the highest of the " + items.length + " regions" : rankH === items.length ? "the lowest of the " + items.length + " regions" :
      "the " + ordinal(rankH) + " highest of the " + items.length + " regions";
    var lede = name + "'s median hourly earnings were " + fmt(it.median_hourly, "NZ$/h") + " in " + R.periodLabel + ", " + rel +
      " the New Zealand figure (" + fmt(nat.median_hourly, "NZ$/h") + ") and " + rk + "." +
      (g5 != null && g5n != null ? " Over the past five years they rose " + g5.toFixed(1) + "%, compared with " + g5n.toFixed(1) + "% for New Zealand overall." : "");

    // The h1 keeps the word "economy" that the pre-rendered page ships with (e.g. "Auckland economy"), so a search
    // for a region's economy still finds the top heading after this script replaces the static markup.
    var head = '<p class="crumb"><a href="/">← Dashboard</a> · <a href="/#regions">All regions</a></p>' +
      "<h1>" + esc(name) + " economy" + ' <span class="tag">' + esc(R.periodLabel) + "</span></h1>";

    var box = function (label, big, small) {
      return '<div class="stat"><span class="label">' + esc(label) + "</span><b>" + big + "</b><small>" + small + "</small></div>";
    };
    var stats =
      box("Median hourly earnings", esc(fmt(it.median_hourly, "NZ$/h")), "New Zealand: " + esc(fmt(nat.median_hourly, "NZ$/h"))) +
      box("Compared with New Zealand", pctHtml(hourlyGap), esc(ordinal(rankH) + " of " + items.length + " regions (hourly)")) +
      box("Median weekly earnings", esc(fmt(it.median_weekly, "NZ$/wk")), "New Zealand: " + esc(fmt(nat.median_weekly, "NZ$/wk")) + " (" + esc(pctText(weeklyGap)) + ")") +
      (g1 != null ? box("Hourly earnings, 1 year", pctHtml(g1), "New Zealand: " + esc(pctText(g1n))) : "") +
      (g5 != null ? box("Hourly earnings, 5 years", pctHtml(g5), "New Zealand: " + esc(pctText(g5n))) : "") +
      box("People in paid employment", esc(fmt(it.people, "000")), esc(peopleShare.toFixed(1) + "% of New Zealand")) +
      (pi ? box("Population, " + P.baseYear, esc(fmt(pBase / 1000, "000")), esc(pShare.toFixed(1) + "% of New Zealand · " + ordinal(pRank) + " largest")) +
            box("Projected growth to " + by1, pctHtml(pGrowth), "New Zealand: " + esc(pctText(pGrowthN))) : "");

    // ---- charts --------------------------------------------------------------------
    var series = function (arr) {
      var out = [];
      years.forEach(function (y, i) { if (arr[i] != null) out.push({ date: y + "-06-30", label: "June " + y, value: arr[i] }); });
      return out;
    };
    var earn = { id: "region_earn", name: name, unit: "NZ$/h", series: [], compare: { name: "New Zealand", series: [] } };
    var relInd = { id: "region_rel", name: name + " relative to New Zealand", unit: "index", series: [] };
    var metric = "hourly";
    function setMetric(m) {
      var key = m === "hourly" ? "median_hourly" : "median_weekly";
      earn.name = name + " median " + m + " earnings";
      earn.unit = m === "hourly" ? "NZ$/h" : "NZ$/wk";
      earn.series = series(hr[key]);
      earn.compare.series = series(hn[key]);
      relInd.name = name + "'s median " + m + " earnings relative to New Zealand";
      relInd.series = series(hr[key].map(function (v, i) { return v != null && hn[key][i] != null ? v / hn[key][i] * 100 : null; }));
    }
    setMetric(metric);

    var popInd = null;
    if (pi) {
      popInd = { id: "region_pop", name: name + " population", unit: "people", fullRange: true, series: P.years.map(function (y) {
        return { date: y + "-06-30", label: y + (y === P.baseYear ? " (base year)" : " (projected)"), value: pi.values[String(y)] };
      }) };
    }

    // ---- regional economy (GDP per person, business units, industries) from data/regional_profile.json ----
    var econ = "", gdpInd = null, bizInd = null, PR = prof && prof.regions ? prof.regions[name] : null, PN = prof ? prof.national : null;
    if (PR) {
      var gy = prof.gdpYears, gk = gy.length - 1, byr = prof.businessYears, bk = byr.length - 1, pnames = Object.keys(prof.regions);
      var pcNow = PR.gdpPerCapita[gk], pcNat = PN.gdpPerCapita[gk];
      var pcRank = 1 + pnames.filter(function (n) { return prof.regions[n].gdpPerCapita[gk] > pcNow; }).length;
      var chg = function (a, i, back) { return (a[i] / a[i - back] - 1) * 100; };
      var pc5 = chg(PR.gdpPerCapita, gk, 5), pc5n = chg(PN.gdpPerCapita, gk, 5);
      var b5 = chg(PR.businesses, bk, 5), b5n = chg(PN.businesses, bk, 5);
      gdpInd = { id: "region_gdppc", name: name + " GDP per person", unit: "NZ$", fullRange: true,
        series: gy.map(function (y, i) { return { date: y + "-03-31", label: "Year to March " + y, value: PR.gdpPerCapita[i] }; }),
        compare: { name: "New Zealand", series: gy.map(function (y, i) { return { date: y + "-03-31", label: "Year to March " + y, value: PN.gdpPerCapita[i] }; }) } };
      var idxOf = function (a) { return byr.map(function (y, i) { return { date: y + "-02-28", label: "February " + y, value: a[i] / a[0] * 100 }; }); };
      bizInd = { id: "region_biz", name: name + " business units (2000 = 100)", unit: "index", fullRange: true, series: idxOf(PR.businesses), compare: { name: "New Zealand", series: idxOf(PN.businesses) } };
      var rowsInd = PR.industries.map(function (x) {
        return "<tr><td>" + esc(capFirst(x.name)) + '</td><td class="num">' + esc(x.share.toFixed(1)) + '%</td><td class="num">' + esc(x.nzShare.toFixed(1)) + "%</td></tr>";
      }).join("");
      var rowsYr = gy.map(function (_, i) { return i; }).slice(-10).reverse().map(function (i) {
        var bi = byr.indexOf(gy[i]), d = (PR.gdpPerCapita[i] / PN.gdpPerCapita[i] - 1) * 100;
        return "<tr><td>" + gy[i] + '</td><td class="num">' + esc(fmt(PR.gdpPerCapita[i], "NZ$")) + '</td><td class="num">' + esc(fmt(PN.gdpPerCapita[i], "NZ$")) +
          '</td><td class="num">' + pctHtml(d) + '</td><td class="num">' + esc(fmt(PR.gdp[i], "NZ$m")) + '</td><td class="num">' + (bi < 0 ? "–" : esc(fmt(PR.businesses[bi], "units"))) + "</td></tr>";
      }).join("");
      var pcGap = (pcNow / pcNat - 1) * 100;
      econ = '<section><h2 class="section-title">Economic activity</h2>' +
        '<p class="lede">' + esc(name) + "'s nominal GDP per person was " + esc(fmt(pcNow, "NZ$")) + " in the " + esc(prof.gdpPeriod) + ", " + esc(pctText(Math.abs(pcGap)).replace(/^[+−]/, "")) +
        (pcGap >= 0 ? " above" : " below") + " the New Zealand figure (" + esc(fmt(pcNat, "NZ$")) + "), " + esc(ordinal(pcRank)) + " highest of the " + pnames.length + " regions.</p>" +
        '<div class="stats s4">' +
          box("Nominal GDP per person, " + gy[gk], esc(fmt(pcNow, "NZ$")), esc(ordinal(pcRank) + " of " + pnames.length + " regions")) +
          box("Nominal GDP per person, 5 years", pctHtml(pc5), "New Zealand: " + esc(pctText(pc5n))) +
          box("Total nominal GDP", esc(fmt(PR.gdp[gk], "NZ$m")), esc((PR.gdp[gk] / PN.gdp[gk] * 100).toFixed(1) + "% of New Zealand")) +
          box("Business units, " + byr[bk], esc(fmt(PR.businesses[bk], "units")), esc(pctText(b5) + " in 5 years (New Zealand " + pctText(b5n) + ")")) +
        "</div>" +
        '<article class="card bigchart">' + ctitle("GDP per person, " + name, "compared with New Zealand") + '<div class="chart-host" data-h="260" id="ch-gdp"></div></article>' + csrc(prof.source, prof.url) +
        '<p class="hint">Nominal GDP per person, years to March: regional GDP in current prices, not real (inflation-adjusted) GDP, so growth includes price rises. Solid line: ' + esc(name) + ". Dashed line: New Zealand overall.</p>" +
        '<article class="card bigchart">' + ctitle("Business units, " + name, "2000 = 100") + '<div class="chart-host" data-h="240" id="ch-biz"></div></article>' + csrc(prof.source, prof.url) +
        '<p class="hint">Business units, February each year, with 2000 set to 100 so the region and New Zealand can be compared.</p>' +
        '<details class="datasec"><summary>Data tables: industries and last ten years</summary><h3 class="group-title">Biggest industries, year to March ' + esc(prof.industryYear) + '</h3>' +
        '<div class="tablewrap"><table class="dtable"><thead><tr><th scope="col">Industry</th><th scope="col" class="num">Share of ' + esc(name.length > 14 ? "region" : name) + ' GDP</th><th scope="col" class="num">New Zealand</th></tr></thead><tbody>' + rowsInd + "</tbody></table></div>" +
        '<h3 class="group-title">Last ten years</h3>' +
        '<div class="tablewrap"><table class="dtable"><thead><tr><th scope="col">Year to March</th><th scope="col" class="num">Nominal GDP per person</th><th scope="col" class="num">New Zealand</th><th scope="col" class="num">Difference</th><th scope="col" class="num">Total nominal GDP</th><th scope="col" class="num">Business units</th></tr></thead><tbody>' + rowsYr + "</tbody></table></div>" + "</details>" +
        '<p class="source">Source: <a href="' + esc(prof.url) + '">' + esc(prof.source) + "</a>. " + esc(prof.licence) + ". " +
          (/\//.test(name) ? "This region combines more than one regional council. " : "") +
          'More on this region elsewhere: <a href="https://webrear.mbie.govt.nz/">MBIE Regional Economic Activity tool</a> · <a href="https://regions.infometrics.co.nz/new-zealand">Infometrics Regional Economic Profile</a> (an independent site, not part of NZ Vitals).</p></section>';
    }

    // ---- housing, work and income, visitors and farming (data/regional_metrics.json) ----
    var mPanes = [], mCharts = [];
    if (M && M.metrics) M.groups.forEach(function (g) {
      var ids = Object.keys(M.metrics).filter(function (k) { return M.metrics[k].group === g.id && M.metrics[k].regions[name]; });
      if (!ids.length) return;
      var blocks = ids.map(function (id) {
        var m = M.metrics[id], rv = m.regions[name], first = mFirst(rv), li = -1, k2;
        for (k2 = rv.length - 1; k2 >= 0; k2--) if (rv[k2] != null) { li = k2; break; }
        var label = mLabel(id, m, name), title = '<h3 class="group-title">' + esc(label) + "</h3>";
        if (li < 0) return '<div class="mblock" id="m-' + esc(id) + '">' + title + '<p class="msum">Not published for this region.</p></div>';
        var yr = m.years[li], v = rv[li], nat = m.national[li], isSum = m.agg === "sum", parts = [];
        var back = Math.min(5, li - first), then = back > 0 ? m.years[li - back] : null;
        var bits = [mTxt(m, v) + " (" + mPeriod(m, yr) + ")"];
        if (!isSum) { var vs = mVsNz(m, v, nat); if (vs) bits.push(vs + " vs New Zealand (" + mTxt(m, nat) + ")"); }
        else if (id !== "intl_visits" && nat) bits.push((v / nat * 100).toFixed(1) + "% of New Zealand");
        var c = back > 0 ? mChange(m, v, rv[li - back]) : null;
        if (c) bits.push(c + " since " + then);
        var rid = "mc-" + id;
        var series = function (arr) { var o = []; m.years.forEach(function (y, i) { if (arr[i] != null) o.push({ date: mDate(m, y), label: m.yearEnd === "census year" ? "Census " + y : "Year to " + m.yearEnd + " " + y, value: arr[i] }); }); return o; };
        var ind = { id: "region_" + id, name: name + " " + label.charAt(0).toLowerCase() + label.slice(1), unit: m.unit, fullRange: true, series: series(rv) };
        if (!isSum) ind.compare = { name: "New Zealand", series: series(m.national) };
        mCharts.push([rid, ind]);
        return '<div class="mblock" id="m-' + esc(id) + '">' +
          '<article class="card bigchart">' + ctitle(label, name) + '<div class="chart-host" data-h="200" id="' + rid + '"></div></article>' +
          '<p class="msum">' + esc(bits.join(" · ")) + "</p>" + csrc(mSource(M, g).source, mSource(M, g).url) +
          '<p class="hint">' + esc(m.why) + (isSum ? "" : " Dashed line: New Zealand overall.") + "</p></div>";
      }).join("");
      mPanes.push({ id: g.id, title: g.title, html: '<section><h2 class="section-title">' + esc(g.title) + "</h2>" + '<div class="mgrid">' + blocks + "</div>" +
        '<p class="source">Source: <a href="' + esc(mSource(M, g).url) + '">' + esc(mSource(M, g).source) + "</a>. " + esc(mSource(M, g).licence) + ". " +
        (g.id !== "children" && /\//.test(name) ? "This region combines more than one regional council, so these figures are averages of the council figures, weighted by population. " : "") + "</p></section>" });
    });
    var tabBtns = [["earn", "Earnings"]].concat(econ ? [["econ", "Economy"]] : [])
      .concat(mPanes.map(function (x) { return [x.id, x.title]; })).concat(popInd ? [["pop", "Population"]] : []);

    var body = head +
      '<div class="hero"><div class="big">' + esc(fmt(it.median_hourly, "NZ$/h")) + " <small>per hour</small></div>" +
        '<div class="hero-meta">Median hourly earnings, ' + esc(R.periodLabel) + " · " + pctHtml(hourlyGap) + " vs New Zealand</div></div>" +
      '<p class="lede">' + esc(lede) + "</p>" +
      '<div class="stats ' + (pi ? "s4" : "s3") + '">' + stats + "</div>" +
      '<div class="seg rptabs" id="ptabs" role="group" aria-label="Sections of this page">' +
        tabBtns.map(function (t, i) { return '<button type="button" data-p="' + esc(t[0]) + '" aria-pressed="' + (i === 0) + '">' + esc(t[1]) + "</button>"; }).join("") + "</div>" +
      '<div id="pp-earn"><section><h2 class="section-title">Earnings over time</h2>' +
      '<div class="ctrl"><div class="seg" id="metric" role="group" aria-label="Earnings measure">' +
        '<button type="button" data-k="hourly" aria-pressed="true">Median hourly</button>' +
        '<button type="button" data-k="weekly" aria-pressed="false">Median weekly</button></div>' +
        '<div class="seg" id="range" role="group" aria-label="Chart time range">' +
          '<button type="button" data-y="5" aria-pressed="false">5Y</button>' +
          '<button type="button" data-y="10" aria-pressed="false">10Y</button>' +
          '<button type="button" data-y="0" aria-pressed="true">Show all</button></div></div>' +
      '<article class="card bigchart">' + ctitle("Median earnings, " + name, "compared with New Zealand") + '<div class="chart-host" data-h="320" id="ch-earn"></div></article>' + csrc("Stats NZ, earnings by region", R.url) +
      '<p class="hint">Years to June. Solid line: ' + esc(name) + ". Dashed line: New Zealand overall. Hover over (or tap) the chart to see the values. On charts that show a level, you can also measure the change between two dates: drag across, tap the two points, or tab to the chart and hold Shift with the arrow keys.</p></section>" +

      '<section><h2 class="section-title">Compared with New Zealand</h2>' +
      '<article class="card bigchart">' + ctitle("Earnings relative to New Zealand", name) + '<div class="chart-host" data-h="240" id="ch-rel"></div></article>' + csrc("Stats NZ, earnings by region", R.url) +
      '<p class="hint" id="relhint"></p></section>' +
        '<details class="datasec"><summary>Earnings data table and downloads</summary><div class="data-actions"><button type="button" class="btn" id="csv">Download earnings CSV</button>' +
        '<button type="button" class="btn" id="png">Download earnings chart (PNG)</button>' +
        '<button type="button" class="btn" id="more"></button></div><div id="dtable"></div></details></div>' +

      (econ ? '<div id="pp-econ" hidden>' + econ + "</div>" : "") +
      mPanes.map(function (x) { return '<div id="pp-' + esc(x.id) + '" hidden>' + x.html + "</div>"; }).join("") +

      (popInd ? '<div id="pp-pop" hidden><section><h2 class="section-title">Population</h2>' +
        '<article class="card bigchart">' + ctitle("Population, " + name, "projections") + '<div class="chart-host" data-h="260" id="ch-pop"></div></article>' + csrc("Stats NZ, subnational population projections", P.url) +
        '<p class="hint">' + esc(P.baseYear) + " is the base year of Stats NZ's projections (30 June). Later points are the " + esc(P.projection.toLowerCase()) +
        " scenario at five-year steps. They are projections, not forecasts.</p></section>" +
        '<details class="datasec"><summary>Population projections table</summary><div id="ptable"></div></details></div>' : "") +

      '<p class="source">Source: <a href="' + esc(R.url) + '">Stats NZ</a>, earnings for people in paid employment by region (years to June)' +
        (pi ? ' and <a href="' + esc(P.url) + '">subnational population projections</a>' : "") + ". Earnings are survey estimates. Benefits and investment income are not included. " +
        (/\//.test(name) ? "This region combines more than one regional council, as in Stats NZ's earnings tables. " : "") + "</p>";

    // previous / next region, north to south
    var pos = items.indexOf(it), pv = pos > 0 ? items[pos - 1] : null, nx = pos < items.length - 1 ? items[pos + 1] : null;
    body += '<nav class="pn" aria-label="Other regions">' +
      (pv ? '<a href="' + esc(rurl(pv.name)) + '">← ' + esc(pv.name) + "</a>" : "<span></span>") +
      (nx ? '<a href="' + esc(rurl(nx.name)) + '">' + esc(nx.name) + " →</a>" : "<span></span>") + "</nav>";
    root.innerHTML = body;

    mountChart($("ch-earn"), earn);
    mountChart($("ch-rel"), relInd);
    if (popInd) mountChart($("ch-pop"), popInd);
    if (gdpInd) { mountChart($("ch-gdp"), gdpInd); mountChart($("ch-biz"), bizInd); }
    mCharts.forEach(function (c) { mountChart($(c[0]), c[1]); });
    $("png").addEventListener("click", function () { saveChart($("ch-earn"), earn, "Stats NZ"); });

    function showTab(id) {
      var btn = $("ptabs").querySelector('button[data-p="' + id + '"]');
      if (!btn) return false;
      [].forEach.call($("ptabs").querySelectorAll("button"), function (x) { x.setAttribute("aria-pressed", String(x === btn)); });
      tabBtns.forEach(function (t) { var el = $("pp-" + t[0]); if (el) el.hidden = t[0] !== id; });
      markScrollers(root);
      charts.forEach(function (f) { f(); });
      return true;
    }

    $("ptabs").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-p]");
      if (b) showTab(b.getAttribute("data-p"));
    });

    // Arriving from the regions comparison: #m-neet opens the tab that holds the NEET rate and scrolls to it, so
    // the reader carries on with the measure they clicked instead of landing on earnings and hunting for it.
    function fromHash() {
      var h = location.hash.replace("#", "");
      if (!h) return;
      var mid = /^m-(.+)$/.exec(h);
      if (mid && M && M.metrics && M.metrics[mid[1]]) {
        if (!showTab(M.metrics[mid[1]].group)) return;
        var block = document.getElementById("m-" + mid[1]);
        if (block) setTimeout(function () { block.scrollIntoView({ block: "start" }); }, 60);
        return;
      }
      showTab(h);
    }
    fromHash();
    window.addEventListener("hashchange", fromHash);

    function relHint() {
      $("relhint").textContent = "100 means the same as New Zealand overall. Above 100, " + name + " is higher; below 100, it is lower. Based on median " +
        metric + " earnings.";
    }
    relHint();

    $("metric").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-k]");
      if (!b || b.getAttribute("data-k") === metric) return;
      metric = b.getAttribute("data-k");
      [].forEach.call($("metric").querySelectorAll("button"), function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      setMetric(metric); relHint(); table();
      charts.forEach(function (f) { f(); });
    });

    // ---- tables and CSV --------------------------------------------------------------
    var all = false;
    function table() {
      var key = metric === "hourly" ? "median_hourly" : "median_weekly", u = metric === "hourly" ? "NZ$/h" : "NZ$/wk";
      var idx = years.map(function (_, i) { return i; }).reverse().filter(function (i) { return hr[key][i] != null; });
      var shown = all ? idx : idx.slice(0, 12);
      $("dtable").innerHTML = '<div class="tablewrap"><table class="dtable"><thead><tr><th scope="col">Year to June</th><th scope="col" class="num">' + esc(name.length > 14 ? "Region" : name) +
        '</th><th scope="col" class="num">New Zealand</th><th scope="col" class="num">Difference</th><th scope="col" class="num">People employed</th></tr></thead><tbody>' +
        shown.map(function (i) {
          var d = hn[key][i] != null ? gap(hr[key][i], hn[key][i]) : null;
          return "<tr><td>" + years[i] + '</td><td class="num">' + esc(fmt(hr[key][i], u)) + '</td><td class="num">' + (hn[key][i] != null ? esc(fmt(hn[key][i], u)) : "–") +
            '</td><td class="num">' + (d == null ? "–" : pctHtml(d)) + '</td><td class="num">' + (hr.people[i] != null ? esc(fmt(hr.people[i], "000")) : "–") + "</td></tr>";
        }).join("") + "</tbody></table></div>";
      markScrollers($("dtable"));
      $("more").textContent = all ? "Show latest 12" : "Show all " + idx.length;
      $("more").hidden = idx.length <= 12;
    }
    table();
    $("more").addEventListener("click", function () { all = !all; table(); });

    if (popInd) {
      $("ptable").innerHTML = '<h3 class="group-title">Population</h3><div class="tablewrap"><table class="dtable"><thead><tr><th scope="col">Year to 30 June</th><th scope="col" class="num">People</th>' +
        '<th scope="col" class="num">Share of New Zealand</th><th scope="col" class="num">Change since ' + esc(P.baseYear) + "</th></tr></thead><tbody>" +
        P.years.map(function (y) {
          var v = pi.values[String(y)], d = (v / pBase - 1) * 100;
          return "<tr><td>" + y + (y === P.baseYear ? " (base year)" : " (projected)") + '</td><td class="num">' + esc(Math.round(v).toLocaleString("en-NZ")) +
            '</td><td class="num">' + esc((v / P.national[String(y)] * 100).toFixed(1)) + '%</td><td class="num">' + (y === P.baseYear ? "–" : pctHtml(d)) + "</td></tr>";
        }).join("") + "</tbody></table></div>";
    }

    $("csv").addEventListener("click", function () {
      var cols = ["median_hourly", "median_weekly", "average_hourly", "average_weekly", "people"];
      var rows = ["year_to_june," + cols.join(",") + ",nz_median_hourly,nz_median_weekly"].concat(years.map(function (y, i) {
        return [y].concat(cols.map(function (c) { return hr[c][i] == null ? "" : hr[c][i]; }),
          [hn.median_hourly[i] == null ? "" : hn.median_hourly[i], hn.median_weekly[i] == null ? "" : hn.median_weekly[i]]).join(",");
      }));
      var a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([rows.join("\n") + "\n"], { type: "text/csv" }));
      a.download = "nz-vitals-" + name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") + ".csv";
      document.body.appendChild(a); a.click(); a.remove();
    });
  }

  function startRegion() {
    rangeYears = 10;  // region pages open on the last ten years
    var profile = fetch("data/regional_profile.json").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
    Promise.all([fetch("data/data.json", { cache: "no-cache" }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json().then(retire);
      }), profile, loadMetrics()])
      .then(function (res) { renderRegion(res[0], res[1], res[2]); setupRange(); showRefreshed(res[0]); })
      .catch(function (err) {
        // A pre-rendered region page keeps its static h1 and key figures when the data fails to load; only region.html's
        // "Loading…" placeholder (which has no h1) is replaced outright.
        var root = $("rpage"), msg = '<p class="status">Could not load data (' + esc(err.message) + ").</p>";
        if (root.querySelector("h1")) root.insertAdjacentHTML("beforeend", msg); else root.innerHTML = msg;
      });
  }

  // ---- release calendar (data/releases.json; the OCR dates are entered by hand) -------------
  // Dates marked "confirmed" come from the Reserve Bank's published schedule; the rest are expected dates and are labelled so.

  var releases = { items: [], calendars: [] };

  function loadReleases() {
    return fetch("data/releases.json", { cache: "no-cache" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { if (j && Array.isArray(j.items)) releases = j; })
      .catch(function () { /* optional: pages work without it */ });
  }

  function todayIso() {
    var d = new Date();
    return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2);
  }
  function daysUntil(iso) {
    var a = iso.split("-"), b = todayIso().split("-");
    return Math.round((Date.UTC(+a[0], +a[1] - 1, +a[2]) - Date.UTC(+b[0], +b[1] - 1, +b[2])) / 864e5);
  }
  function upcoming(id) {
    return (releases.items || []).filter(function (r) { return r.date >= todayIso() && (!id || (r.ids || []).indexOf(id) >= 0); })
      .sort(function (a, b) { return a.date < b.date ? -1 : 1; });
  }
  // "Wed 9 Dec 2026" for confirmed dates, "Mid Dec 2026 (expected)" for the rest.
  function releaseWhen(r) {
    if (r.confirmed === false) return (r.label || isoToText(r.date)) + " (expected)";
    var d = new Date(r.date + "T00:00:00Z");
    return ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d.getUTCDay()] + " " + isoToText(r.date);
  }
  function inDays(r) {
    if (r.confirmed === false) return "";
    var n = daysUntil(r.date);
    return n === 0 ? "today" : n === 1 ? "tomorrow" : "in " + n + " days";
  }
  function releasesHtml(limit) {
    var list = upcoming().slice(0, limit || 5);
    if (!list.length) return "";
    var rows = list.map(function (r) {
      return '<li class="rel"><span class="rel-date">' + esc(releaseWhen(r)) + (inDays(r) ? ' <small>' + esc(inDays(r)) + "</small>" : "") +
        '</span><span class="rel-name">' + esc(r.name) + ' <small>' + esc(r.body || "") + "</small></span></li>";
    }).join("");
    // The caveat is about estimated dates, so it is shown only when one of the dates listed is estimated. Shown
    // unconditionally, it would tell readers to doubt dates that releases.json has already confirmed.
    var hasExpected = list.some(function (r) { return r.confirmed === false; });
    if (!hasExpected) return '<ul class="rels">' + rows + "</ul>";
    var links = (releases.calendars || []).map(function (c) { return '<a href="' + esc(c.url) + '">' + esc(c.name) + "</a>"; }).join(" · ");
    return '<ul class="rels">' + rows + "</ul>" +
      '<p class="hint">Dates marked "expected" are estimates from past release patterns, so check the official calendars: ' + links + ".</p>";
  }

  // ---- briefing page (briefing.html): one printable page of every connected indicator ----------

  function renderBriefing(data) {
    var root = $("briefing"), by = {}, sources = {}, soon = [];
    data.indicators.forEach(function (i) { by[i.id] = i; });
    var real = data.indicators.filter(function (i) { return !i.placeholder && i.series.length; });
    var asof = real.map(function (i) { return latest(i).date; }).sort().pop();
    var used = {};
    var groups = GROUPS.map(function (g) {
      return { title: g.title, inds: g.ids.filter(function (id) { return by[id]; }).map(function (id) { used[id] = 1; return by[id]; }) };
    });
    var rest = data.indicators.filter(function (i) { return !used[i.id]; });
    if (rest.length) groups.push({ title: "More", inds: rest });

    var html = '<h1>NZ economy briefing</h1>' +
      '<p class="lede">Newest figure: ' + esc(asof ? isoToText(asof) : "–") + (data.updated ? " · Site data refreshed " + esc(isoToText(data.updated)) : "") +
      ". Figures are the latest readings from official sources.</p>" +
      '<div class="data-actions no-print"><button type="button" class="btn" id="print">Print or save as PDF</button></div>';
    groups.forEach(function (g) {
      var rows = "";
      g.inds.forEach(function (ind) {
        if (ind.placeholder || !ind.series.length) { soon.push(ind.name); return; }
        var c = CFG[ind.id] || {}, chg = c.change ? delta(ind, c.change) : null, cx = context(ind), l = latest(ind);
        var move = rateMove(ind), period = fmtDate(l), note = c.changeNote || "";
        if (move) {
          period = "In effect from " + fmtDate(move.since);
          chg = move.change;
          note = "from " + fmtI(move.from, ind);
        }
        var was = wasText(ind, chg);
        if (was) { chg = was; note = "a year ago"; }
        var unit = c.suffix || (/share of gdp/i.test(ind.name) ? "of GDP" : "");
        sources[ind.source] = ind.url;
        rows += '<tr><th scope="row"><a href="' + esc(indHref(ind.id)) + '">' + esc(c.label || ind.name) + "</a></th>" +
          '<td class="num"><b>' + esc(fmtI(l.value, ind)) + "</b>" + (unit ? " " + esc(unit) : "") + "</td>" +
          "<td>" + esc(period) + '</td><td class="num">' + (chg ? chgHtml(chg) + " <small>" + esc(note) + "</small>" : "–") + "</td>" +
          "<td>" + (cx ? esc(cx.text) : "–") + "</td></tr>";
      });
      // The section's name sits in the first header cell as well as above the table. On paper a table can run
      // over a page break, and the repeated header is then the only thing at the top of the page: without this
      // the reader gets a column of figures with no idea which group they belong to.
      if (rows) html += '<h2 class="group-title">' + esc(g.title) + '</h2><div class="tablewrap"><table class="dtable brief"><caption class="sr-only">' + esc(g.title) + ': latest readings</caption><thead><tr>' +
        '<th scope="col"><span class="th-screen">Indicator</span><span class="th-print">' + esc(g.title) + '</span></th><th scope="col" class="num">Latest</th>' +
        '<th scope="col">Period</th><th scope="col" class="num">Change</th><th scope="col">Context</th></tr></thead><tbody>' + rows + "</tbody></table></div>";
    });
    if (upcoming().length) html += '<h2 class="group-title">Coming up</h2>' + releasesHtml(5);
    html += '<h2 class="group-title">In four questions</h2><div class="qgrid" id="bq"></div>';
    if (soon.length) html += '<p class="hint">Not yet connected to official data: ' + esc(soon.join(", ")) + ".</p>";
    html += '<p class="source">Sources: ' + Object.keys(sources).map(function (n) { return '<a href="' + esc(sources[n]) + '">' + esc(n) + "</a>"; }).join(" · ") +
      ". Context notes compare each reading with the history held here, which runs back to the start of each series. " +
      "This page is for general information only and is not financial advice. " + SITE_HOST + "</p>";
    root.innerHTML = html;
    QUESTIONS.forEach(function (q) { $("bq").appendChild(question(q, by)); });
    $("print").addEventListener("click", function () { window.print(); });
    markScrollers(root);
  }

  function startBriefing() {
    // The briefing claims to list every connected indicator, so it needs the MBIE and child-poverty series
    // too. Without them it silently dropped 18 of them and the whole Crime and education group.
    Promise.all([fetchData().then(function (d) { showRefreshed(d); return d; }), loadMetrics(), loadNotes(), loadReleases()])
      .then(function (res) {
        var data = res[0];
        try { addMbie(data, res[1]); } catch (e) { /* the national series still list */ }
        renderBriefing(data);
      })
      .catch(function (err) { loadFailed($("briefing"), err); });
  }

  // ---- updates page (updates.html): the feed, in a form a person can read --------------
  // The feed file itself is XML. Browsers used to pretty-print it; Chrome no longer does, so a reader who clicks
  // "Updates" in the footer would otherwise land on a wall of markup and reasonably conclude the site is broken.
  // This page is the human end of the same data: the feed is still there for machines, linked from here.
  function startUpdates() {
    var root = $("updates");
    var copy = $("feedcopy"), addr = $("feedurl");
    if (addr) addr.textContent = SITE_URL + "feed.xml";
    fetch("data/data.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; }).then(showRefreshed);
    if (copy && addr) {
      copy.addEventListener("click", function () {
        var t = addr.textContent;
        var done = function () { copy.textContent = "Copied"; setTimeout(function () { copy.textContent = "Copy feed address"; }, 1600); };
        copyText(t, done);
      });
    }
    fetch("data/feed_items.json").then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (d) {
        var items = (d && d.items) || [];
        if (!items.length) {
          root.innerHTML = '<h2>Recent updates</h2><p class="status">No new figures have been published since the ' +
            'feed started. Entries appear here as each official release lands \u2014 the release dates are on the ' +
            '<a href="/#coming-up">home page</a>.</p>';
          return;
        }
        // One heading per day of publishing, so a reader can see a release morning at a glance.
        var html = '<h2>Recent updates</h2><div class="feedlist">', day = null;
        items.forEach(function (i) {
          if (i.published !== day) { day = i.published; html += '<h3 class="feedday">' + esc(isoToText(day)) + "</h3>"; }
          var v = typeof i.value === "number" ? fmtI(i.value, i) : "a new reading";
          // A daily series is labelled with its ISO date; show it as dates are shown elsewhere.
          var daily = ISO_DAY.test(String(i.label));
          html += '<div class="feeditem"><p class="feedline"><a href="' + esc("/" + (i.slug || "")) + '">' +
            esc(i.name) + "</a> \u2014 <strong>" + esc(v) + "</strong> " + (daily ? "on " + esc(isoToText(i.label)) : "for " + esc(i.label)) + "</p>" +
            '<p class="feedsrc">' + esc(i.source || "official statistics") + "</p></div>";
        });
        root.innerHTML = html + "</div>";
      });
  }

  // ---- topic page (one part of the economy): charts for the indicators in that section --------
  // The page already carries a table of current readings, written by prerender.py so the figures exist
  // without JavaScript. This replaces it with the same chart cards the Trends section uses.
  function startSection() {
    var grid = $("secgrid");
    var meta = document.querySelector('meta[name="nzv-section"]');
    var ids = ((meta && meta.getAttribute("content")) || "").split(",").filter(Boolean);
    if (!ids.length) return;
    setupRange();
    fetch("data/data.json", { cache: "no-cache" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json().then(retire); })
      .then(function (data) {
        var by = {};
        data.indicators.forEach(function (i) { by[i.id] = i; });
        var inds = ids.map(function (id) { return by[id]; }).filter(function (i) { return i && !i.placeholder; });
        if (!inds.length) return;            // keep the table rather than empty the page
        grid.innerHTML = "";
        inds.forEach(function (ind) {
          var card = trendCard(ind, 3);
          grid.appendChild(card);
          var host = card.querySelector(".chart-host");
          if (host) mountChart(host, ind);
        });
        showRefreshed(data);
      })
      .catch(function () { /* the pre-rendered table stays, which is the point of it */ });
  }

  // ---- start ----------------------------------------------------------------

  if ($("secgrid")) { startSection(); return; }
  // A link such as /#trends is followed by the browser before the charts exist, and everything drawn above the section
  // afterwards pushes it down the page. So go there again once the page is built, and for a moment after while late
  // charts settle, unless the reader has started scrolling. On Back or a reload the browser restores the position itself.
  function holdSection() {
    var h = location.hash.slice(1);
    if (!h) return;
    var el = $(/^trends-/.test(h) ? "trends" : $("pane-" + h) ? "regions" : h), moved = false;
    var nav = window.performance && performance.getEntriesByType ? performance.getEntriesByType("navigation")[0] : null;
    if (!el || (nav && nav.type !== "navigate")) return;
    var stop = function () { moved = true; };
    ["wheel", "touchstart", "keydown", "mousedown"].forEach(function (e) { window.addEventListener(e, stop, { once: true, passive: true }); });
    [0, 150, 500, 1200, 2500].forEach(function (ms) {
      setTimeout(function () { if (!moved) el.scrollIntoView({ behavior: "auto", block: "start" }); }, ms);
    });
  }

  if ($("updates")) { startUpdates(); return; }
  if ($("briefing")) { startBriefing(); return; }
  if ($("detail")) { startDetail(); return; }
  if ($("rpage")) { startRegion(); return; }
  setupRange();
  // The at-risk figures come from their own file, so they are drawn (or dropped) on their own.
  fetch("data/at_risk.json").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
    .then(function (d) {
      optional("atrisk", function () {
        renderAtRisk(d);
        if ($("atrisk-grid") && !$("atrisk-grid").children.length) $("atrisk").hidden = true;
      });
    });
  Promise.all([
    loadReleases(),
    loadRevisions(),
    fetch("data/data.json", { cache: "no-cache" }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json().then(retire);
    }).then(function (d) { showRefreshed(d); return d; }),
    // The map is optional: if it fails to load, the bars still show.
    fetch("data/nz-regions.json").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }),
    fetch("data/regional_profile.json").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }),
    loadMetrics()
  ])
    .then(function (res) {
      var data = res[2], geo = res[3] && res[3].regions ? res[3] : null, profile = res[4], metrics = res[5];
      try { addMbie(data, metrics); } catch (e) { metrics = null; }
      var by = {};
      data.indicators.forEach(function (ind) { by[ind.id] = ind; });

      findRecessions(data);
      initSeen(data);
      // The tile grid shows a fixed, even set of 12 (2 rows of 6, 3 of 4 or 6 of 2) so every row is full.
      // Everything else is still charted under Trends and has its own page.
      var shown = 0;
      KEY_TILES.forEach(function (id) { if (by[id]) { $("tiles").appendChild(tile(by[id])); shown++; } });
      if (!shown) throw new Error("no indicators");
      // The grid has a fixed column count so every tile is the same width. When the tiles do not divide into it
      // exactly, blanks finish the last row, otherwise the bordered block ends with a notch cut out of it.
      // The widest layout is six across; a blank is enough to close a row at any of the narrower counts too.
      for (var fi = shown % 6; fi && fi < 6; fi++) {
        var blank = document.createElement("div");
        blank.className = "tile filler";
        blank.setAttribute("aria-hidden", "true");
        $("tiles").appendChild(blank);
      }
      optional("questions", function () {
        QUESTIONS.forEach(function (q) { $("qgrid").appendChild(question(q, by)); });
      });
      optional("potential", function () {
        if (!$("potential-grid")) return;
        ["output_gap", "potential_growth"].forEach(function (id) {
          if (!by[id]) return;
          var card = trendCard(by[id], 3), host = card.querySelector(".chart-host");
          card.id = "estimate-" + id;   // the same series also has a card under Trends, and ids must be unique
          card.setAttribute("data-find", (by[id].name + " output gap potential growth " + (by[id].source || "")).toLowerCase());
          $("potential-grid").appendChild(card);
          if (host) mountChart(host, by[id]);
        });
        if ($("potential-grid").children.length) $("potential").hidden = false;
      });
      optional("releases", function () {
        if (!$("releases") || !upcoming().length) return;
        $("releases-body").innerHTML = releasesHtml(4);
        $("releases").hidden = false;
      });
      // One Regions section with a tab for each view. Economy and Population are optional: their tabs only appear
      // when the data is there (data/regional_profile.json, and population in data.json).
      // Each tab is drawn on its own: a bad file costs that tab, and the section goes only if none can be drawn.
      var tabs = [];
      var tab = function (id, title, draw) {
        try { if (draw() !== false) tabs.push([id, title]); }
        catch (e) {
          if (window.console) console.warn("Skipped regions tab " + id + ": " + e.message);
          if ($("pane-" + id)) $("pane-" + id).hidden = true;
        }
      };
      if (profile && profile.regions && $("economy-body")) tab("economy", "Economy", function () { renderEconomy(profile, $("economy-body"), geo); });
      optional("regions", function () {
        if (metrics && metrics.metrics) metrics.groups.forEach(function (g) {
          tab(g.id, g.title, function () {
            var host = ensurePane(g.id, g.blurb);
            return !!host && renderMetricGroup(metrics, g, host, geo);
          });
        });
        tab("earnings", "Earnings", function () { renderRegions(data.regions, $("regions-body"), geo); });
        if (data.population && $("population-body")) tab("population", "Population", function () { renderPopulation(data.population, $("population-body"), geo); });
        if (!tabs.length) throw new Error("no regional data");
        setupRegionTabs(tabs);
      });
      optional("trends", function () {
        renderTrends(data);
        trimRange($("range"), data.indicators);
      });

      // "As of" = the date of the newest real (non-placeholder) observation.
      var real = data.indicators.filter(function (i) { return !i.placeholder; })
        .map(function (i) { return latest(i).date; }).sort().pop();
      // The newest observation and the date the site was rebuilt are different things, so the header shows both.
      // One date standing for both claimed every series was as current as the most frequent one.
      $("asof").textContent = real ? isoToText(real) : (data.updated ? isoToText(data.updated) : "–");
      $("status").remove();
      holdSection();
    })
    .catch(function (err) {
      $("status").textContent = "Could not load data (" + err.message + ").";
      // Headings with nothing under them look broken.
      ["key-indicators", "questions", "potential", "regions", "trends", "releases"].forEach(function (id) {
        var sec = $(id);
        if (sec && !sec.querySelector(".tile")) sec.hidden = true;
      });
    });
})();
