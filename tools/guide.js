"use strict";

const byId = id => document.getElementById(id);
const value = id => byId(id).value.trim();
const routes = {
  notice: ["받은 서류의 제목과 기한 확인", "docs/시작하기.html#받은-서류의-제목으로-찾기"],
  claim: ["소장을 받았을 때", "docs/civil/06-소장을-받았을-때.html", "답변서-예시"],
  order: ["지급명령을 받았을 때", "docs/시작하기.html#6-소장이나-지급명령을-받았다", "지급명령-이의신청서-예시"],
  defense: ["고소당했을 때", "docs/criminal/05-고소당했을-때.html"],
  loan: ["대여금 사례와 대입표", "cases/civil/대여금.html", "소장-대여금-예시", "지급명령신청서-예시"],
  rent: ["보증금 반환 사례와 대입표", "cases/civil/임대차보증금.html", "소장-보증금-예시"],
  fraud: ["중고거래 사기 사례와 대입표", "cases/criminal/중고거래-사기.html", "고소장-사기-예시"],
  debt: ["개인회생·파산 신청 안내", "docs/civil/08-개인회생-파산-신청.html"],
  other: ["전체 상황별 안내", "docs/시작하기.html#내-상황-고르기"]
};

function navigate() {
  const tabs = [...document.querySelectorAll("nav a")];
  const current = tabs.find(tab => tab.hash === location.hash) || tabs[0];
  for (const tab of tabs) {
    byId(tab.hash.slice(1)).hidden = tab !== current;
    if (tab === current) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  window.scrollTo(0, 0);
  if (location.hash) current.focus({preventScroll: true});
}
window.addEventListener("hashchange", navigate);
navigate();

const completed = new Map();
function showRoute() {
  const route = value("route");
  byId("papers").hidden = route !== "notice";
  const key = route === "notice" ? value("paper") : route;
  const [title, path, ...forms] = routes[key] || routes.other;
  const links = byId("links");
  links.replaceChildren();
  function link(label, href) {
    const a = document.createElement("a");
    a.href = "../" + href;
    a.textContent = label + " →";
    links.append(a);
  }
  if (key) {
    link(title, path);
    for (const form of forms) link(form.replaceAll("-", " "), "templates/" + form + ".html");
    link("무료 상담 창구", "docs/무료-창구.html");
  }
  const steps = ["받은 서류와 날짜, 정해진 일정을 확인했습니다",
    "필요한 절차와 준비 자료를 안내서에서 확인했습니다"];
  if (key === "defense") {
    steps.push("출석 일정과 연락할 곳을 확인했습니다", "변호인 또는 상담 창구를 확인했습니다");
  } else {
    if (forms.length) steps.push("내 상황에 맞는 서식을 공식 서식과 비교했습니다");
    steps.push("필요한 자료를 정리했습니다", "제출할 곳과 기한을 직접 확인했습니다",
      "제출한 서류와 접수 내역을 보관했습니다", "다음에 확인할 일정을 기록했습니다");
  }
  byId("topic").textContent = key ? title : "공통 준비 사항";
  if (!completed.has(key)) completed.set(key, new Set());
  const done = completed.get(key);
  function update() {
    byId("progress").max = steps.length;
    byId("progress").value = done.size;
    byId("score").textContent = done.size + " / " + steps.length + " 완료";
  }
  byId("items").replaceChildren(...steps.map((step, i) => {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = done.has(i);
    box.onchange = () => {
      if (box.checked) done.add(i);
      else done.delete(i);
      update();
    };
    const label = document.createElement("label");
    label.append(box, step);
    return label;
  }));
  byId("reset").onclick = () => { done.clear(); showRoute(); };
  update();
}
byId("route").onchange = () => { byId("paper").selectedIndex = 0; showRoute(); };
byId("paper").onchange = showRoute;
byId("print").onclick = () => window.print();
showRoute();

function configure() {
  const mode = value("mode");
  byId("amountBox").hidden = mode === "period";
  byId("dates").hidden = mode === "stamp" || mode === "cost";
  byId("costBox").hidden = mode !== "cost";
  byId("startLabel").textContent = mode === "period" ? "기준일" : "시작일";
  byId("interestBox").hidden = mode !== "interest";
  byId("periodBox").hidden = mode !== "period";
  byId("stampNote").hidden = mode !== "stamp";
  byId("result").textContent = "";
}
byId("mode").onchange = configure;
byId("calculator").oninput = () => { byId("result").textContent = ""; };
configure();

function positive(id) {
  const raw = value(id);
  if (id === "amount" && raw.replaceAll(",", "").length > 18) throw Error("금액은 18자리까지 입력하세요.");
  if (id === "count" && raw.length > 5) throw Error("기간은 5자리까지 입력하세요.");
  if (!/^(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)$/.test(raw) || !BigInt(raw.replaceAll(",", ""))) {
    throw Error("금액이나 기간에 0보다 큰 정수를 입력하세요.");
  }
  return BigInt(raw.replaceAll(",", ""));
}
function dateInput(id) {
  const text = value(id);
  if (!/^\d{4}-\d\d-\d\d$/.test(text)) throw Error("날짜를 확인하세요.");
  return new Date(text + "T00:00:00Z");
}
const extraDays = new Set([
  "2026-02-16",
  "2026-02-17",
  "2026-02-18",
  "2026-03-02",
  "2026-05-24",
  "2026-05-25",
  "2026-06-03",
  "2026-08-17",
  "2026-09-24",
  "2026-09-25",
  "2026-09-26",
  "2026-10-05",
  "2027-02-06",
  "2027-02-07",
  "2027-02-08",
  "2027-02-09",
  "2027-05-03",
  "2027-05-13",
  "2027-07-19",
  "2027-08-16",
  "2027-09-14",
  "2027-09-15",
  "2027-09-16",
  "2027-10-04",
  "2027-10-11",
  "2027-12-27"
]);
function period() {
  const start = dateInput("start");
  const last = new Date(start);
  const closed = new Set();
  if (value("closed")) {
    for (const part of value("closed").split(",")) {
      const day = part.trim();
      const ms = Date.parse(day + "T00:00:00Z");
      if (!/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(day) || day.startsWith("0000") ||
          !Number.isFinite(ms) || new Date(ms).toISOString().slice(0, 10) !== day) {
        throw Error("휴무일은 실제 날짜를 YYYY-MM-DD 형식으로 쉼표로 구분하세요.");
      }
      closed.add(ms);
    }
  }
  const n = Number(positive("count"));
  if (value("unit") === "개월") {
    // 기준일 다음 날과 대응하는 날이 없으면 해당 월 말일까지 센다.
    last.setUTCDate(last.getUTCDate() + 1);
    const day = last.getUTCDate();
    last.setUTCMonth(last.getUTCMonth() + n + 1, 0);
    last.setUTCDate(Math.min(day - 1, last.getUTCDate()));
  } else {
    last.setUTCDate(last.getUTCDate() + n * (value("unit") === "주" ? 7 : 1));
  }
  if (last.getUTCFullYear() > 9999) throw Error("기간이 너무 깁니다.");
  const prep = new Date(last);
  const fixed = new Set(["01-01", "03-01", "05-01", "05-05", "06-06", "07-17", "08-15", "10-03", "10-09", "12-25"]);
  while ([0, 6].includes(prep.getUTCDay()) || closed.has(prep.getTime()) ||
         extraDays.has(prep.toISOString().slice(0, 10)) ||
         (prep.getUTCFullYear() >= 2026 && fixed.has(prep.toISOString().slice(5, 10)))) {
    prep.setUTCDate(prep.getUTCDate() - 1);
  }
  const format = d => d.toISOString().slice(0, 10) + " (" + "일월화수목금토"[d.getUTCDay()] + ")";
  if (prep <= start) return "계산상 마지막 날  " + format(last) +
    "\n기준일 이후 준비할 평일이 없습니다. 즉시 담당 기관에 문의하세요.";
  return "계산상 마지막 날  " + format(last) + "\n준비일 (법정 기한 아님)  " + format(prep);
}

const won = amount => amount.toLocaleString("ko-KR") + "원";
function stampRows(v) {
  // 배수를 먼저 적용하고 끝수를 버리도록 1만 배 단위에서 계산한다.
  const raw = v < 10000000n ? v * 50n :
    v < 100000000n ? v * 45n + 50000000n :
    v < 1000000000n ? v * 40n + 550000000n : v * 35n + 5550000000n;
  return [["소장", raw], ["지급명령", raw / 10n], ["항소장", raw * 3n / 2n], ["상고장", raw * 2n]]
    .map(([name, amount]) => {
      const paper = amount < 10000000n ? 1000n : amount / 1000000n * 100n;
      return [name, paper, paper * 9n / 1000n * 100n];
    });
}
function stamps(v) {
  return stampRows(v).map(([name, paper, electronic]) =>
    name + " · 종이 " + won(paper) + " / 전자 " + won(electronic)).join("\n");
}
function filingCost(amount) {
  const kind = value("kind");
  const rates = value("court") === "지법" ? {소액:10, 일반:15, 지급명령:6, 항소:12} : {소액:3, 지급명령:1};
  const rounds = rates[kind];
  if (!rounds) throw Error("시·군법원은 소액과 지급명령만 지원합니다.");
  if (!/^\d{1,4}$/.test(value("people")) || Number(value("people")) < 2) {
    throw Error("전체 당사자 수는 2~9999명으로 입력하세요.");
  }
  if (kind === "소액" && amount > 30000000n) throw Error("소액사건의 소가가 3천만원을 넘습니다. 사건 유형을 확인하세요.");
  const label = {지급명령:"지급명령", 항소:"항소장"}[kind] || "소장";
  const fees = stampRows(amount).find(row => row[0] === label);
  return ["종이", "전자"].map((mode, i) => {
      const count = Number(value("people")) - (i && rounds > 6 ? 1 : 0);
      const service = BigInt(count * rounds * 5640);
      const fee = fees[i + 1];
      return mode + " · 인지 " + won(fee) + " + 송달료 " + won(service) +
        " (" + count + "명 × " + rounds + "회 × 5,640원) = " + won(fee + service);
    }).join("\n");
}
function calculate() {
  if (value("mode") === "period") return period();
  const amount = positive("amount");
  if (value("mode") === "cost") return filingCost(amount);
  if (value("mode") === "stamp") return stamps(amount);
  const days = (dateInput("end") - dateInput("start")) / 86400000 + 1;
  if (days < 1) throw Error("끝 날은 시작일보다 빠를 수 없습니다.");
  const rate = value("rate");
  if (rate.length > 16) throw Error("이율은 소수점을 포함해 16자까지 입력하세요.");
  if (!/^\d+(\.\d+)?$/.test(rate)) throw Error("연 이율을 0 이상의 숫자로 입력하세요.");
  const scale = 10n ** BigInt((rate.split(".")[1] || "").length);
  const interest = amount * BigInt(rate.replace(".", "")) * BigInt(days) / (36500n * scale);
  return days + "일 동안의 이자  " + won(interest);
}
byId("calculator").onsubmit = event => {
  event.preventDefault();
  try { byId("result").textContent = calculate(); }
  catch (error) { byId("result").textContent = error.message; }
};

const text = byId("text");
const findings = byId("findings");
const privateInfo = /(?<!\d)(?:\d{6}[ \t]*(?:[-–][ \t]*)?[1-8]\d{6}|01[016789][- .]?\d{3,4}[- .]?\d{4}|0(?:2|[3-6]\d)[- .]?\d{3,4}[- .]?\d{4})(?!\d)|(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g;
// 법령·증거 인용에도 대괄호가 쓰이므로 서식에서 쓰는 문구 전체만 대조합니다.
const draftFields = new Set([
  "이름", "성명", "주민등록번호", "생년월일", "자녀 이름", "회사 이름", "학생 이름", "채권자 이름",
  "주소", "본점 주소", "송달받을 주소", "도로명주소", "번호", "전화번호", "팩스번호", "전자우편",
  "날짜", "연도", "월", "일", "연도. 월. 일.", "연도. 월.", "날짜, 시각", "시각", "시작일", "종료일",
  "계약일", "선고일", "기간", "장소", "법원 이름", "법원", "재판부", "사건번호", "사건명", "죄명",
  "기관명과 항고 사건번호", "기각 통지 없이 신청하면: 예외 사유와 그 사유가 생긴 날",
  "금액", "은행", "계좌번호", "상대방 수", "상대방 수 + 1", "자료 이름", "첨부할 자료명", "통수",
]);
const draftChoices = new Set([
  "유/무", "있음/없음", "해당 사항 있음/없음", "인정/부인/모름", "취소/○일 정지",
  "원고/피고", "피고/원고", "고소인/고발인", "신청인/계약자/피보험자", "학생과 같음/다르면 각각",
  "판결/지급명령", "독촉장/소장", "불승인/부지급", "사고/진단", "소득 활동/가사와 육아",
  "문자/내용증명", "전화/문자/메일/서면", "고단/고정/고약", "경찰서/공소청/법원 재판부",
]);
function inspect(line) {
  const issues = [];
  if (/\[\s*\]|_{2,}|○{2,}|\[가림\]/.test(line)) issues.push("빈칸 또는 가림 표시");
  let field = false, choice = false, optional = false;
  for (const [, raw] of line.matchAll(/\[([^\[\]]+)\]/g)) {
    const label = raw.trim().replace(/\s+/g, " ");
    if (draftFields.has(label)) field = true;
    if (draftChoices.has(label.replace(/ ?\/ ?/g, "/"))) choice = true;
    if (["알면", "항고한 경우만", "기각된 경우만"].includes(label)) optional = true;
  }
  if (field) issues.push("서식에 남은 입력 항목 확인");
  if (choice) issues.push("여러 보기 중 해당하는 내용만 남기세요");
  if (optional) issues.push("선택 입력 항목 확인");
  if (/김갑동|이을순|김병순/.test(line)) issues.push("서식 예시와 같은 이름 확인");
  if (line.search(privateInfo) !== -1) issues.push("개인정보 형식");
  for (const [, y, m, d] of line.matchAll(/(?<!\d)(\d{4})[-./년]\s*(\d{1,2})[-./월]\s*(\d{1,2})(?!\d)/g)) {
    const iso = [y, m.padStart(2, "0"), d.padStart(2, "0")].join("-");
    const date = new Date(iso + "T00:00:00Z");
    if (+y === 0 || isNaN(date) || !date.toISOString().startsWith(iso)) {
      issues.push("없는 날짜");
      break;
    }
  }
  return issues;
}
text.oninput = () => { findings.textContent = ""; };
function canInspect() {
  if (text.value.length <= 100000) return true;
  findings.textContent = "10만 자를 넘었습니다. 초안을 나눠서 점검하세요. 아직 처리하지 않았습니다.";
  return false;
}
byId("check").onclick = () => {
  if (!canInspect()) return;
  if (!text.value.trim()) { findings.textContent = "점검할 초안을 입력하세요."; return; }
  const flagged = [];
  text.value.split("\n").forEach((line, index) => {
    const issues = inspect(line);
    if (issues.length) flagged.push((index + 1) + "행 · " + issues.join(", "));
  });
  findings.textContent = flagged.join("\n") || "지정한 형식이 발견되지 않았습니다. 원문과 직접 대조하세요.";
};
byId("mask").onclick = () => {
  if (!canInspect()) return;
  let count = 0;
  text.value = text.value.replace(privateInfo, () => { count++; return "[가림]"; });
  findings.textContent = count + "곳을 가렸습니다. 이름과 계좌 등은 직접 확인하세요.";
};
function clearDraft() { text.value = ""; findings.textContent = ""; }
byId("clear").onclick = clearDraft;
window.addEventListener("pagehide", () => {
  clearDraft();
  byId("calculator").reset();
  configure();
});
