"use strict";
const $ = (x) => document.getElementById(x),
  esc = (s) =>
    String(s ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
const icon = (n) =>
  '<svg class="icon" aria-hidden="true"><use href="#i-' + n + '"/></svg>';
const btn = (act, title, svg = "", cl = "", label = "") =>
  '<button type="button" ' +
  (["save", "add", "xlsx", "html"].includes(act) ? 'id="' + act + '" ' : "") +
  'data-act="' +
  esc(act) +
  '" class="' +
  cl +
  '" ' +
  (label ? 'aria-label="' + esc(label) + '" title="' + esc(label) + '"' : "") +
  ">" +
  (svg ? icon(svg) : "") +
  title +
  "</button>";
const opt = (id, label, current) =>
  '<option value="' +
  esc(id) +
  '" ' +
  (current === id ? "selected" : "") +
  ">" +
  esc(label) +
  "</option>";
const offline = !!window.SAMPLE,
  states = { pending: "待复核", accepted: "已保留", rejected: "已排除" },
  modes = {
    archive: "档案复查",
    sample: "专题回放",
    cloud: "专题回放",
    import: "资料导入",
    live: "联网检索",
  },
  phase = {
    done: "已完成",
    failed: "失败",
    cancelled: "已取消",
    queued: "等待中",
    running: "正在执行",
  };
const pages = {
  desk: ["研究工作台", "panels-top-left"],
  library: ["证据检索", "scan-search"],
  compare: ["版本比较", "diff"],
  trace: ["执行记录", "activity"],
  brief: ["研究简报", "file-text"],
};
const sources = {
  archive: "历史原文",
  curated: "官网摘录",
  page: "网页正文",
  snippet: "检索摘要",
  import: "导入资料",
};
let job,
  files = [],
  current = "",
  config = {},
  token = "",
  section = "desk",
  tab = "all",
  panel = "evidence",
  query = "",
  state = "",
  grade = "",
  sort = "score",
  shown = [],
  focus = "",
  pending = 0,
  toastTimer,
  loadVersion = 0,
  searchVersion = 0;
const space = '<span class="space"></span>',
  local = () => [window.SAMPLE, ...(window.EXTRAS || [])],
  selected = () => shown.find((l) => l.id === current);
function notify(msg) {
  clearTimeout(toastTimer);
  $("toast").textContent = msg;
  $("toast").hidden = false;
  toastTimer = setTimeout(() => ($("toast").hidden = true), 2600);
}
function err(e) {
  if ($("modal").open && $("tip")) {
    $("tip").textContent = e.message;
    return;
  }
  $("alert").textContent = e.message;
  $("alert").hidden = false;
}
async function api(path, data, binary = false, headers = {}) {
  const r = await fetch("/api/" + path, {
    method: data ? "POST" : "GET",
    headers: {
      "Content-Type": "application/json",
      "X-TradeLens-Key": token,
      ...headers,
    },
    body: data ? JSON.stringify(data) : undefined,
  });
  if (r.status === 401 && !token) {
    token = prompt("请输入本地访问密钥") || "";
    if (token) return api(path, data, binary, headers);
  }
  if (!r.ok) {
    const d = (await r.json()).detail;
    throw Error(typeof d === "string" ? d : "请检查 JSON 字段、数据类型和长度");
  }
  return binary ? r.blob() : r.json();
}
const path = () => "jobs/" + job.id;
async function load(id, lid = "", eid = "", page = "desk") {
  const v = ++loadVersion;
  clearTimeout(pending);
  const j = offline
    ? local().find((x) => x.id === id)
    : await api("jobs/" + id);
  if (v !== loadVersion) return;
  job = j;
  section = page;
  panel = "evidence";
  current = lid;
  focus = eid;
  query = grade = state = "";
  tab = "all";
  sort = "score";
  $("alert").hidden = true;
  rail();
  render();
  if (["queued", "running"].includes(j.status))
    pending = setTimeout(() => load(id).catch(err), 1000);
}
async function refresh(id) {
  files = offline
    ? local().map((j) => ({ id: j.id, ...j.spec, status: j.status }))
    : await api("jobs");
  await load(id || files[0].id);
}
function rail() {
  $("rail").innerHTML =
    '<div class="brand"><svg viewBox="0 0 34 34" fill="none"><circle cx="15" cy="15" r="12" stroke="#242520" stroke-width="3"/><path d="M23 23l9 9" stroke="#242520" stroke-width="4"/><path stroke="#d44526" stroke-width="3.2" d="M0 17h11l5-9 3 13 5-9h10"/></svg>TradeLens<sup>02</sup>' +
    space +
    btn("hide", "", "x", "mobile", "关闭导航") +
    "</div>" +
    (offline
      ? btn("switch", "切换专题", "layers-2", "dark")
      : btn("add", "新建调研", "plus", "dark")) +
    Object.entries(pages)
      .filter(([k]) => k !== "compare" || !offline)
      .map(([k, [name, i]]) =>
        btn(
          "page:" + k,
          name + space + (k === "library" ? "<kbd>/</kbd>" : ""),
          i,
          section === k ? "active" : "",
        ),
      )
      .join("") +
    '<div class="navlabel">研究档案　' +
    files.length +
    '</div><div class="jobs">' +
    files
      .map((f, i) =>
        btn(
          "load:" + f.id,
          '<span class="dot"></span><span class="cut">' +
            esc(f.alias || f.market + " · " + f.product) +
            "</span>" +
            (files.filter((y) => y.product === f.product).length > 1 && !offline
              ? '<span class="mono">' + f.id.slice(0, 4) + "</span>"
              : ""),
          "",
          "" + (f.id === job.id ? "current" : ""),
          "档案 " + (i + 1) + " / " + f.id.slice(0, 7),
        ),
      )
      .join("") +
    '</div><div class="system row"><i class="dot ok"></i>' +
    (offline ? "离线阅读 · 只读" : "本地服务已连接") +
    space +
    btn("help", "", "circle-alert", "compact", "使用说明") +
    "</div>";
}
function render() {
  const s = job.spec;
  $("top").innerHTML =
    btn("menu", "", "menu", "mobile", "导航") +
    '<span class="optional">研究档案</span><span class="optional">/</span><b class="cut">' +
    esc(s.market + " · " + s.product) +
    '</b><span class="optional mono">#' +
    job.id.slice(0, 6) +
    "</span>" +
    space +
    btn(
      "page:library",
      '<span class="optional">搜原文</span>',
      "search",
      "",
      "检索证据",
    ) +
    (job.status === "done"
      ? offline
        ? btn("md", "下载简报", "download", "border")
        : btn("html", "离线报告", "file-text", "border") +
          btn("xlsx", "Excel", "download", "dark")
      : "");
  if (job.status !== "done" && section !== "library")
    return report(
      phase[job.status],
      "<p>" +
        esc(job.error) +
        "</p>" +
        (["running", "queued"].includes(job.status)
          ? btn("cancel", "取消调研", "", "border")
          : "") +
        steps(),
    );
  if (section === "library") return library();
  if (section === "compare") return compare();
  if (section === "trace") return trace();
  if (section === "brief") return brief();
  const risks = job.leads.filter((x) => x.flags.length).length;
  $("desk").innerHTML =
    '<section class="left"><div class="hero"><div><div class="kicker">' +
    (s.market === "德国" ? '<span class="flag"></span>' : "") +
    esc(s.market) +
    "　/　" +
    modes[s.mode] +
    "</div><h1>" +
    esc(s.product) +
    "</h1><small>" +
    job.leads.length +
    " 个研究对象　·　" +
    job.unique +
    " 条证据　·　" +
    esc(s.asof) +
    "</small></div>" +
    (["sample", "cloud"].includes(s.mode)
      ? '<svg aria-hidden="true" viewBox="0 0 300 170"><use href="#' +
        (s.mode === "sample" ? "robot" : "server") +
        '"/></svg>'
      : "") +
    "</div>" +
    warnings() +
    '<div class="tabs">' +
    [
      ["all", "全部", job.leads.length],
      ["risk", "需核查", risks],
      [
        "conflict",
        "疑似矛盾",
        job.leads.filter((x) => x.conflicts.length).length,
      ],
      [
        "accepted",
        "已保留",
        job.leads.filter((x) => x.status === "accepted").length,
      ],
    ]
      .map(([k, label, n]) =>
        btn(
          "tab:" + k,
          label + '<span class="count">' + n + "</span>",
          "",
          tab === k ? "on" : "",
        ),
      )
      .join("") +
    "</div>" +
    '<div class="row tools"><div class="search">' +
    icon("search") +
    '<input type="search" id="q" aria-label="筛选" placeholder="搜索企业、地点或引文" value="' +
    esc(query) +
    '"></div><select id="status" aria-label="复核状态">' +
    opt("", "全部状态", state) +
    Object.keys(states)
      .map((k) => opt(k, states[k], state))
      .join("") +
    '</select><select id="grade" aria-label="等级">' +
    ["", "A", "B", "C", "待核"]
      .map((k) => opt(k, k || "全部等级", grade))
      .join("") +
    '</select><select id="sort" aria-label="排序">' +
    opt("score", "优先级 ↓", sort) +
    opt("date", "最新资料", sort) +
    opt("count", "证据最多", sort) +
    "</select></div>" +
    '<table><thead><tr><th style="width:39%">研究对象</th><th style="width:22%">主要信号</th><th style="width:16%">评分</th><th style="width:10%">引文</th><th>复核</th></tr></thead><tbody id="rows"></tbody></table><div class="foot" id="count"></div></section><aside id="detail"></aside>';
  $("q").oninput = (e) => {
    query = e.target.value;
    filter();
  };
  $("status").onchange = (e) => {
    state = e.target.value;
    filter();
  };
  $("grade").onchange = (e) => {
    grade = e.target.value;
    filter();
  };
  $("sort").onchange = (e) => {
    sort = e.target.value;
    filter();
  };
  filter();
}
function filter() {
  const latest = (l) =>
    l.evidence.reduce((v, e) => (v > e.date ? v : e.date), "");
  shown = job.leads.filter(
    (l) =>
      (tab === "all" ||
        (tab === "risk" && l.flags.length) ||
        (tab === "conflict" && l.conflicts.length) ||
        (tab === "accepted" && l.status === "accepted")) &&
      (!grade || l.grade === grade) &&
      (!state || state === l.status) &&
      [
        l.name,
        l.entity,
        ...l.evidence.flatMap((e) => [
          e.site,
          e.quote,
          e.note,
          e.topic,
          e.label,
        ]),
      ]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  if (sort === "date") shown.sort((a, b) => latest(b).localeCompare(latest(a)));
  if (sort === "count")
    shown.sort((a, b) => b.evidence.length - a.evidence.length);
  if (!selected()) current = shown[0]?.id;
  $("rows").innerHTML =
    shown
      .map(
        (l, i) =>
          '<tr tabindex="0" class="' +
          (l.id === current ? "sel" : "") +
          '" data-act="pick:' +
          l.id +
          '"><td><div class="row"><span class="num">' +
          String(i + 1).padStart(2, "0") +
          '</span><div class="cut"><b>' +
          esc(l.name) +
          '</b><small class="cut">' +
          esc(l.lead.site || l.entity) +
          '</small></div></div></td><td class="signal ' +
          (l.conflicts.length ? "risk" : "") +
          '">' +
          (l.conflicts.length ? "疑似矛盾" : esc(l.lead.label)) +
          '</td><td><div class="score">' +
          l.score +
          '<span class="ticks">' +
          Array.from(
            { length: 5 },
            (_, i) =>
              '<i class="' + (l.score >= 20 * (i + 1) ? "fill" : "") + '"></i>',
          ).join("") +
          '</span></div></td><td class="mono">' +
          l.evidence.length +
          '</td><td class="status ' +
          l.status +
          '"><i class="dot"></i>' +
          states[l.status] +
          "</td></tr>",
      )
      .join("") ||
    '<tr><td colspan="5">没有匹配的记录。' +
      btn("reset", "清除筛选", "", "border") +
      "</td></tr>";
  $("count").innerHTML =
    "显示 " +
    shown.length +
    " / " +
    job.leads.length +
    "　·　合并 " +
    (job.inputs - job.unique - job.invalid) +
    " 条重复　·　无效 " +
    job.invalid +
    " 条" +
    space +
    "<kbd>↑</kbd><kbd>↓</kbd> 切换";
  detail();
}
function highlight(e) {
  let t = e.quote,
    k = e.hit || "",
    pos = t.toLowerCase().indexOf(k.toLowerCase());
  return !k || pos < 0
    ? esc(t)
    : esc(t.slice(0, pos)) +
        "<mark>" +
        esc(t.slice(pos, pos + k.length)) +
        "</mark>" +
        esc(t.slice(pos + k.length));
}
function article(e, i) {
  return (
    '<article id="e' +
    e.eid +
    '" class="article ' +
    (focus === e.eid ? "focus" : "") +
    '"><div class="row letter"><span class="kicker">REF ' +
    String(i + 1).padStart(2, "0") +
    "</span>" +
    esc(sources[e.source]) +
    " " +
    (e.polarity === "negative" ? '<b class="risk">否定 / 失效词</b>' : "") +
    space +
    '<span class="mono">' +
    esc(e.date || "日期未知") +
    "</span></div><h3>" +
    esc(e.topic || e.label) +
    '</h3><blockquote lang="en">' +
    highlight(e) +
    "</blockquote><p>" +
    esc(e.note) +
    '</p><div class="row" style="margin-top:12px"><a target="_blank" rel="noopener noreferrer" href="' +
    esc(e.url) +
    '">' +
    icon("arrow-up-right") +
    " " +
    esc(new URL(e.url).hostname) +
    "</a>" +
    space +
    btn("copy:" + e.eid, "", "copy", "compact", "复制引文和链接") +
    '</div><small class="mono">' +
    e.eid +
    "　·　" +
    esc(e.captured.slice(0, 10)) +
    " 收录</small>" +
    (e.parent
      ? '<p class="mute">来源任务 #' + esc(e.parent.slice(0, 6)) + "</p>"
      : "") +
    "</article>"
  );
}
function detail() {
  let l = selected();
  if (!l) {
    $("detail").innerHTML =
      '<div class="readbody empty">选择一条研究记录以查看证据。</div>';
    return;
  }
  let i = shown.indexOf(l),
    logs = job.history.filter((r) => r.lead === l.id);
  let body = "";
  if (panel === "evidence")
    body =
      (l.conflicts.length
        ? '<div class="warn">同主题出现正反表述，可能属于不同时间或项目。' +
          l.conflicts
            .map(
              (pair) =>
                "<div>" +
                pair
                  .map((id) =>
                    btn(
                      "jump:" + id,
                      "引文 " + (1 + l.evidence.findIndex((e) => e.eid === id)),
                      "",
                      "compact",
                    ),
                  )
                  .join(" ↔ ") +
                "</div>",
            )
            .join("") +
          "</div>"
        : "") +
      '<div class="question"><b>下一步核查</b>' +
      esc(
        l.lead.next || "核实发文主体、项目地域、日期及是否存在公开采购渠道。",
      ) +
      "</div>" +
      (l.ai
        ? '<div class="question"><b>模型建议</b>' +
          esc(l.ai.question) +
          "<p>" +
          esc(l.ai.quote) +
          "</p></div>"
        : "") +
      l.evidence.map(article).join("");
  if (panel === "score")
    body =
      "<h2>" +
      l.score +
      " / 100　" +
      l.grade +
      '</h2><p class="mute">调研顺序，不代表采购概率。以下为主证据得分与多页补分。</p><br>' +
      Object.entries({
        相关性: 35,
        业务信号: 25,
        时效: 20,
        来源: 15,
        多页面: 5,
      })
        .map(
          ([k, max]) =>
            '<div class="row">' +
            k +
            space +
            l.reasons[k] +
            " / " +
            max +
            '</div><div class="bar"><div style="width:' +
            (100 * l.reasons[k]) / max +
            '%"></div></div>',
        )
        .join("") +
      "<p>命中词　" +
      esc(l.lead.hit || "无") +
      "</p><p>核查项　" +
      esc(l.flags.join("、") || "未触发规则") +
      '</p><p class="mute">A ≥ 85，B ≥ 65，其他为 C。非样本、疑似矛盾或信号不足保持待核，人工结论另行记录。多页可能来自同一机构。</p>';
  if (panel === "mail")
    body = l.draft
      ? "<pre>" +
        esc(l.draft) +
        "</pre>" +
        btn("copy:draft", "复制草稿", "copy", "border") +
        '<p class="mute">模板草稿，未发送。请先核实企业身份。</p>'
      : "已排除或存在未解决的矛盾，联系草稿已拦截。";
  if (panel === "history")
    body =
      logs
        .map(
          (r) =>
            '<div class="item"><small>v' +
            r.rev +
            " · " +
            esc(r.stamp) +
            "</small><h3>" +
            states[r.status] +
            "</h3><p>" +
            esc(r.comment) +
            "</p></div>",
        )
        .reverse()
        .join("") || '<p class="empty">暂无复核记录。</p>';
  $("detail").innerHTML =
    '<div class="readhead"><div class="row"><span class="kicker">证据阅读器</span>' +
    space +
    '<span class="mono">' +
    (i + 1) +
    " / " +
    shown.length +
    "</span>" +
    btn("prev", "", "chevron-left", "compact", "上一条") +
    btn("next", "", "chevron-right", "compact", "下一条") +
    "</div><h2>" +
    esc(l.name) +
    "</h2><small>" +
    esc(l.entity) +
    "　·　" +
    esc(l.flags.join(" / ") || "多页记录") +
    '</small><div class="tabs">' +
    [
      ["evidence", "原文 " + l.evidence.length],
      ["score", "评分依据"],
      ["mail", "英文草稿"],
      ["history", "复核 " + logs.length],
    ]
      .map(([k, n]) => btn("panel:" + k, n, "", panel === k ? "on" : ""))
      .join("") +
    '</div></div><div class="readbody">' +
    body +
    "</div>" +
    (offline
      ? '<div class="decision mute">只读快照　·　' +
        states[l.status] +
        "　" +
        esc(l.comment) +
        "</div>"
      : '<div class="decision"><textarea id="comment" rows="2" maxlength="1000" placeholder="记录判断依据或待确认的问题…" aria-label="复核依据">' +
        esc(l.comment) +
        '</textarea><div class="row"><select id="choice" aria-label="复核结论">' +
        Object.entries(states)
          .map(([k, v]) => opt(k, v, l.status))
          .join("") +
        "</select>" +
        btn("save", "保存复核", "check", "dark") +
        "</div></div>");
  if (focus && $("e" + focus))
    $("e" + focus).scrollIntoView({ block: "nearest" });
}
function report(title, content) {
  $("desk").innerHTML =
    '<section class="report"><div class="kicker">' +
    esc(job.spec.market) +
    "　/　" +
    esc(job.spec.product) +
    "</div><h1>" +
    esc(title) +
    "</h1>" +
    content +
    "</section>";
}
function library() {
  report(
    "证据检索",
    '<p class="mute">' +
      (offline
        ? "在当前快照内匹配原文和摘要。"
        : "跨任务全文检索 · 按 BM25 相关度排序，最多返回 100 条。") +
      ' 点击结果定位原文。</p><div class="search">' +
      icon("search") +
      '<input id="term" maxlength="120" type="search" placeholder="例如 humanoid、焊接、AWS"></div><div id="matches"></div>',
  );
  let tm;
  $("term").focus();
  $("term").oninput = (e) => {
    clearTimeout(tm);
    const q = e.target.value.trim();
    const rev = ++searchVersion;
    tm = setTimeout(async () => {
      try {
        const hits =
          !q || offline
            ? (offline ? local() : [job])
                .flatMap((j) =>
                  (j.leads || []).flatMap((l) =>
                    l.evidence.map((e) => ({
                      ...e,
                      job: j.id,
                      lead: l.id,
                      name: l.name,
                      product: j.spec.product,
                    })),
                  ),
                )
                .filter((x) =>
                  [x.name, x.quote, x.note, x.site, x.topic]
                    .join(" ")
                    .toLowerCase()
                    .includes(q.toLowerCase()),
                )
                .slice(0, 100)
            : await api("search?q=" + encodeURIComponent(q));
        if (rev !== searchVersion || !$("matches")) return;
        $("matches").innerHTML =
          "<small>" +
          (q ? "匹配结果" : "档案预览") +
          "　" +
          hits.length +
          "</small>" +
          hits
            .map((x) =>
              btn(
                "hit:" + x.job + ":" + x.lead + ":" + x.eid,
                "<small>" +
                  esc(x.product) +
                  "　/　" +
                  esc(x.date || "未知日期") +
                  "　#" +
                  x.job.slice(0, 6) +
                  "</small><h3>" +
                  esc(x.name) +
                  "　" +
                  esc(x.topic) +
                  "</h3><p>" +
                  esc(x.quote) +
                  "</p>",
                "",
                "item",
              ),
            )
            .join("");
      } catch (e) {
        err(e);
      }
    }, 140);
  };
  $("term").dispatchEvent(new Event("input"));
}
async function compare() {
  const id = job.id,
    other = files.filter(
      (f) =>
        f.id !== id &&
        f.market === job.spec.market &&
        f.product === job.spec.product &&
        f.status === "done",
    );
  report(
    "版本比较",
    "<p>按规范化网址比对两个任务的引文指纹。未采集到的页面不会被判定为已删除。</p><br>" +
      (other.length
        ? '<select id="baseline" aria-label="基准任务">' +
          other
            .map((f) => opt(f.id, f.created + " #" + f.id.slice(0, 6)))
            .join("") +
          '</select><div id="changes"></div>'
        : '<p class="empty">没有同市场、同产品的已完成任务。可导入更新后的资料再比较。</p>'),
  );
  if (!other.length) return;
  $("baseline").onchange = async () => {
    const base = $("baseline").value;
    try {
      const data = await api(path() + "/compare/" + base);
      if (id !== job.id || $("baseline")?.value !== base) return;
      $("changes").innerHTML =
        "<h2>" +
        data.length +
        " 个页面发生变化</h2>" +
        data
          .map(
            (x) =>
              '<div class="item"><span class="redtext">' +
              x.kind +
              "</span>　" +
              esc(x.entity) +
              '<p><a target="_blank" rel="noreferrer" href="' +
              esc(x.url) +
              '">' +
              esc(x.url) +
              "</a></p><p>此前　" +
              esc(x.before.join(" / ") || "无") +
              "</p><p>本次　" +
              esc(x.after.join(" / ") || "无") +
              "</p></div>",
          )
          .join("");
    } catch (e) {
      err(e);
    }
  };
  $("baseline").onchange();
}
const warnings = () =>
  (job.warnings || [])
    .map((x) => '<div class="warn">' + esc(x) + "</div>")
    .join("");
const steps = () =>
  job.trace
    .map(
      (t, i) =>
        '<div class="item row"><span class="mono redtext">' +
        String(i + 1).padStart(2, "0") +
        "</span>　<b>" +
        esc(t.name) +
        '</b>　<span class="mono">' +
        t.duration +
        " ms</span>　<small>" +
        esc(t.stamp) +
        '</small><p class="mute">' +
        esc(t.summary) +
        "</p></div>",
    )
    .join("");
function trace() {
  report(
    "执行记录",
    warnings() +
      "<p>" +
      modes[job.spec.mode] +
      "　/　" +
      (job.spec.ai ? "已请求模型辅助" : "规则引擎") +
      "　/　执行轮次 " +
      job.gen +
      "　/　规则 " +
      esc(job.version) +
      "</p><h2>已提交的步骤</h2>" +
      steps() +
      '<h2>检索计划</h2><p class="mute">' +
      (job.spec.mode === "live"
        ? "以下为计划查询，调用失败请查看警告。"
        : "本任务未执行网络搜索。以下为本地检索词或备选词。") +
      "</p>" +
      job.queries
        .map((q) => '<div class="item">' + esc(q) + "</div>")
        .join("") +
      "<h2>质量检查</h2><p>输入 " +
      job.inputs +
      " 条，排除 " +
      job.invalid +
      " 条，保留 " +
      job.unique +
      " 条。疑似矛盾按同来源域、同类业务表述及地点进行规则匹配，需人工判断时间与对象。</p>",
  );
}
const allowed = () =>
  job.leads.filter((l) => l.status !== "rejected" && !l.blocked);
function brief() {
  const rows = allowed();
  report(
    "研究简报",
    '<div class="row wrap"><span class="mute">截至 ' +
      esc(job.spec.asof) +
      " · " +
      rows.length +
      " 条可展示，排除或拦截 " +
      (job.leads.length - rows.length) +
      " 条</span>" +
      space +
      btn("md", "下载 Markdown", "download", "border") +
      '</div><div class="notice">调研优先级仅用于安排核查。以下保留待复核线索，未验证企业采购意向。' +
      (job.spec.mode === "cloud"
        ? "云基础设施投资可能包括非 AI 业务，各公告的投资口径不可直接相加。"
        : "") +
      "</div>" +
      rows
        .map(
          (l) =>
            '<section class="notice"><small>' +
            states[l.status] +
            " · " +
            l.lead.label +
            " · " +
            esc(l.lead.date || "未知日期") +
            "</small><h3>" +
            esc(l.name) +
            "</h3><p>" +
            esc(l.lead.note || l.lead.quote) +
            "</p><p>核查建议　" +
            esc(l.lead.next || "核对原文与发文主体") +
            "</p><p>" +
            esc(l.comment) +
            "</p>" +
            btn(
              "hit:" + job.id + ":" + l.id + ":" + l.lead.eid,
              "查看证据 " + l.evidence.length,
              "arrow-right",
              "compact redtext",
            ) +
            "</section>",
        )
        .join(""),
  );
}
function download(data, ext) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(data);
  a.download = "TradeLens-" + job.id.slice(0, 7) + "." + ext;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 8000);
}
function md() {
  const clean = (s) =>
    String(s || "")
      .replace(/[\r\n]+/g, " ")
      .replace(/[\\\x60*_[\]<>#|!]/g, (x) => "\\" + x);
  const lines = [
    "# " + clean(job.spec.market) + " · " + clean(job.spec.product),
    job.spec.asof +
      " ｜ " +
      modes[job.spec.mode] +
      " ｜ 含待复核资料，不能推断采购意向。",
  ];
  for (const l of allowed()) {
    lines.push(
      "## " + clean(l.name) + " · " + states[l.status],
      clean(l.lead.note),
      clean(l.lead.next),
      clean(l.comment),
    );
    for (const e of l.evidence)
      lines.push(
        "> " + clean(e.quote),
        clean(e.date) +
          " · " +
          e.eid +
          " · <" +
          e.canonical.replace(/[<>]/g, encodeURIComponent) +
          ">",
      );
  }
  download(
    new Blob([lines.join("\n\n")], { type: "text/markdown;charset=utf-8" }),
    "md",
  );
}
function modal(title, content) {
  $("modal").innerHTML =
    '<div class="row"><h2>' +
    title +
    "</h2>" +
    space +
    btn("close", "", "x", "compact", "关闭") +
    "</div>" +
    content;
  $("modal").showModal();
}
function add() {
  modal(
    "新建调研",
    '<form id="new"><div class="fields"><label>资料来源<select id="source">' +
      [
        ["sample", "德国工业机器人 · 公开资料回放"],
        ["cloud", "德国 AI 数据中心 · 公开资料回放"],
        ["archive", "历史档案 · 检索并补查同一主体"],
        ["case", "矛盾引文练习 · 模拟数据"],
        ["import", "本地资料 · JSON / CSV"],
        ["live", "联网检索 · Brave Search"],
      ]
        .map(([k, t]) => opt(k, t))
        .join("") +
      '</select></label><label>市场<input id="market" required maxlength="50"></label><label>产品<input id="product" required maxlength="80"></label><label id="kw">检索词<input id="keyword" maxlength="120" placeholder="例如 humanoid 或 焊接"></label><div id="upload"><input type="file" id="file" accept=".csv,.json"><p>UTF-8，最多 1,000 行。必填 url 和 quote。<a href="/assets/import.json" download>JSON 示例</a> · <a href="/assets/import.csv" download>CSV 示例</a></p></div><label><input type="checkbox" id="ai"> 允许模型读取主题和部分引文</label></div><p id="tip"></p><button id="go" class="dark">开始调研</button></form>',
  );
  $("source").onchange = () => {
    const m = $("source").value,
      fixed = !["import", "live", "archive"].includes(m);
    $("market").value = fixed ? "德国" : job.spec.market;
    $("product").value =
      m === "cloud" ? "AI 数据中心" : fixed ? "工业机器人" : job.spec.product;
    $("market").disabled = $("product").disabled = fixed;
    $("ai").disabled = fixed || !config.ai;
    $("ai").checked = false;
    $("kw").hidden = m !== "archive";
    $("upload").hidden = m !== "import";
    $("go").disabled = m === "live" && !config.live;
    $("tip").textContent = $("go").disabled
      ? "请在启动前配置 BRAVE_API_KEY。"
      : fixed
        ? "本次不调用外部服务。"
        : config.ai
          ? "模型辅助为可选项。"
          : "未配置模型密钥，使用规则引擎。";
  };
  $("source").onchange();
  $("new").onsubmit = async (e) => {
    e.preventDefault();
    $("go").disabled = true;
    try {
      let d = {
        mode: $("source").value,
        product: $("product").value,
        market: $("market").value,
        ai: $("ai").checked,
      };
      if (d.mode === "archive") d.keyword = $("keyword").value;
      if (d.mode === "import") {
        const f = $("file").files[0];
        if (!f || f.size > 5e6) throw Error("请选择 5 MB 以内的文件");
        const t = (await f.text()).replace(/^\uFEFF/, "");
        d.rows = f.name.toLowerCase().endsWith(".csv")
          ? (await api("parse-csv", { text: t })).rows
          : JSON.parse(t);
      }
      if (d.mode === "case") {
        d.mode = "import";
        d.rows = await (await fetch("/assets/conflict.json")).json();
      }
      const r = await api("jobs", d, false, {
        "Idempotency-Key": crypto.randomUUID(),
      });
      $("modal").close();
      await refresh(r.id);
    } catch (x) {
      err(x);
    } finally {
      if ($("go")) $("go").disabled = false;
    }
  };
}
async function act(cmd) {
  const [a, b, c, d] = cmd.split(":");
  $("alert").hidden = true;
  if (a === "menu") return $("rail").classList.add("show");
  $("rail").classList.remove("show");
  if (a === "hide") return;
  if (a === "close") return $("modal").close();
  if (a === "help")
    return modal(
      "如何使用",
      "<p>↑ ↓ 切换对象，按 / 搜原文。在右侧查看评分、核对链接和阅读联系草稿。</p><p>研究分数由规则计算。正反引文仅是风险提示，保留冲突对象前需填写依据。离线快照不写入后端。</p>",
    );
  if (a === "switch")
    return modal(
      "研究档案",
      files
        .map((f) =>
          btn(
            "load:" + f.id,
            esc(f.alias || f.market + " · " + f.product),
            "folder-open",
            "item",
          ),
        )
        .join(""),
    );
  if (a === "load" || a === "hit") {
    if ($("modal").open) $("modal").close();
    await load(b, c, d);
    if (a === "hit" && innerWidth <= 900) $("detail")?.scrollIntoView();
    return;
  }
  if (a === "page") {
    section = b;
    rail();
    render();
    $("desk").scrollTop = 0;
    return;
  }
  if (a === "add") return add();
  if (a === "cancel") {
    await api(path() + "/cancel", {});
    return load(job.id);
  }
  if (a === "md") return md();
  if (a === "xlsx" || a === "html")
    return download(await api(path() + "/export." + a, null, true), a);
  if (a === "reset" || a === "tab") {
    tab = b || "all";
    state = grade = query = focus = "";
    panel = "evidence";
    return render();
  }
  if (a === "panel" || a === "jump") {
    panel = a === "jump" ? "evidence" : b;
    focus = a === "jump" ? b : "";
    return detail();
  }
  if (!shown.length) return;
  if (["next", "prev", "pick"].includes(a)) {
    const i = shown.indexOf(selected());
    current =
      a === "pick"
        ? b
        : shown[(i + (a === "next" ? 1 : -1) + shown.length) % shown.length].id;
    focus = "";
    filter();
    if (innerWidth <= 900) $("detail").scrollIntoView();
    else document.querySelector("tr.sel")?.scrollIntoView({ block: "nearest" });
    return;
  }
  const l = selected();
  if (a === "copy") {
    const e = l.evidence.find((x) => x.eid === b);
    const t = b === "draft" ? l.draft : e.quote + "\n" + e.url;
    try {
      await navigator.clipboard.writeText(t);
      notify("已复制");
    } catch {
      modal("复制内容", "<pre>" + esc(t) + "</pre>");
    }
    return;
  }
  if (a === "save") {
    const id = job.id,
      updated = await api(path() + "/review/" + l.id, {
        rev: l.rev,
        status: $("choice").value,
        comment: $("comment").value,
      });
    if (job.id !== id) return;
    job = updated;
    render();
    notify("已保存复核记录");
  }
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]");
  if (b) act(b.dataset.act).catch(err);
  else if (!$("rail").contains(e.target)) $("rail").classList.remove("show");
});
document.addEventListener("keydown", (e) => {
  if (
    $("modal").open ||
    ["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName) ||
    e.ctrlKey ||
    e.metaKey
  )
    return;
  if (e.key === "/" && job) {
    e.preventDefault();
    act("page:library").catch(err);
    return;
  }
  if (section !== "desk" || !$("rows")) return;
  if (e.key === "Enter" && e.target.tagName === "TR") e.target.click();
  if (["ArrowDown", "ArrowUp"].includes(e.key)) {
    e.preventDefault();
    act(e.key === "ArrowUp" ? "prev" : "next").catch(err);
  }
});
(async () => {
  if (!offline) config = await api("config");
  const first =
    offline && local().find((j) => j.spec.mode === location.hash.slice(1));
  await refresh(first ? first.id : undefined);
  if (offline)
    window.addEventListener("hashchange", () => {
      const j = local().find((x) => x.spec.mode === location.hash.slice(1));
      if (j) load(j.id).catch(err);
    });
})().catch(err);
