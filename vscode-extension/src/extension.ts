// 시작점: 명령·화면 등록
import * as vscode from "vscode";
import { Agent, Mode, MODES } from "./agent";
import { TESTS } from "./attach";
import { Ai } from "./ai";
import { Duty } from "./duty";
import { SCHEME } from "./edits";
import { Finding, Gateway, Memory, Model, Recorder, Rule } from "./gateway";
import { History } from "./history";
import { lang, langOf, LESSON, T } from "./i18n";
import { ChatPanel, KnowledgeTree, setGuard } from "./panel";
import { Secure } from "./secure";
import { Talk } from "./talk";
import { pathMark, safeUrl } from "./text";
import { TASK, Team } from "./team";

let working: Duty | undefined;
/** 창을 닫을 때 하던 작업 반납. 시간이 부족하면 기한 뒤 서버가 회수. */
export const deactivate = (): Promise<void> | undefined => working?.stop();

/** 언어를 바꾼 뒤 창 다시 열기 안내. 새로 고른 언어로 표시. */
async function askReload(): Promise<void> {
  const next = langOf(vscode.workspace.getConfiguration("teamcode").get<string>("language"), vscode.env.language);
  if (next === lang) return;
  const [text, yes] = { ko: ["창을 다시 열면 화면 언어가 바뀝니다.", "다시 열기"], en: ["Reload the window to change the display language.", "Reload"], ja: ["ウィンドウを再読み込みすると画面の言語が変わります。", "再読み込み"] }[next];
  if (await vscode.window.showInformationMessage(`Team Code: ${text}`, yes) === yes) await vscode.commands.executeCommand("workbench.action.reloadWindow");
}

export async function activate(ctx: vscode.ExtensionContext) {
  const log = vscode.window.createOutputChannel("Team Code", { log: true });
  const gw = new Gateway(ctx.secrets), rec = new Recorder(gw, ctx.workspaceState, log), agent = new Agent(gw, rec, log, { plugin: vscode.Uri.joinPath(ctx.extensionUri, "opencode-plugin").fsPath, data: ctx.globalStorageUri.fsPath },
    new History(ctx.storageUri && vscode.Uri.joinPath(ctx.storageUri, "conversations").fsPath)), talk = new Talk(gw, agent, log);
  setGuard(() => agent.guard());
  const first = vscode.workspace.getConfiguration("teamcode").get<string>("mode", "ask");
  if (first in MODES) agent.mode = first as Mode;
  const panel = new ChatPanel(ctx.extensionUri, agent, talk), tree = new KnowledgeTree(agent, gw), team = new Team(agent, gw), duty = working = new Duty(agent, gw, rec, log), secure = new Secure(agent, log), ai = new Ai(gw, agent);
  void vscode.commands.executeCommand("setContext", "teamcode.lang", lang);
  // 메뉴 이름이 언어별로 다른 명령(manifest.mjs)도 같은 동작 실행
  const on = (id: string, fn: (...a: never[]) => unknown) => ctx.subscriptions.push(...["", ".ko", ".ja"].map(l => vscode.commands.registerCommand(id + l, async (...a: unknown[]) => {
    try { return await fn(...a as never[]); } catch (e) { log.error(e as Error); void vscode.window.showErrorMessage(`Team Code: ${(e as Error).message}`); }
  })));

  const bar = vscode.window.createStatusBarItem("teamcode.status", vscode.StatusBarAlignment.Right, 90);
  bar.name = "Team Code";
  bar.command = "teamcode.chat.focus";
  bar.text = "$(comment-discussion) Team Code";
  bar.show();
  let joined = "";
  const badge = () => {
    const st = agent.store, ai = agent.me?.kind === "ai" ? ` ${agent.me.name}(AI)` : "";
    bar.text = duty.on ? `$(${duty.task ? "sync~spin" : "hubot"})${ai} ${duty.task ?? ""} ${duty.text.slice(0, 40)}` : st ? `$(${ai ? "hubot" : "comment-discussion"}) Team Code${ai || T` 노하우 ${st.memories}`}` : "$(warning) Team Code";
  };

  ctx.subscriptions.push(log, agent, talk, bar, team, duty, secure, duty.onChange(badge),
    vscode.workspace.registerTextDocumentContentProvider(TASK, team),
    vscode.workspace.registerTextDocumentContentProvider(SCHEME, agent.edits),
    vscode.window.registerWebviewViewProvider("teamcode.chat", panel, { webviewOptions: { retainContextWhenHidden: true } }),
    Object.assign(vscode.window.createTreeView("teamcode.knowledge", { treeDataProvider: tree }), { title: T("노하우") }),
    vscode.workspace.onDidChangeConfiguration(e => { if (e.affectsConfiguration("teamcode.language")) void askReload(); }),
    vscode.window.onDidChangeActiveTextEditor(() => panel.context()),
    vscode.window.onDidChangeTextEditorSelection(() => panel.context()),
    vscode.workspace.onDidChangeWorkspaceFolders(() => void agent.refresh().catch(() => undefined)),
    vscode.workspace.onDidGrantWorkspaceTrust(() => void agent.refresh().catch(() => undefined)),
    agent.onUi(e => {
      if (e.type !== "store") return;
      badge();
      void vscode.commands.executeCommand("setContext", "teamcode.kind", e.store && agent.me?.kind);
      bar.tooltip = e.store ? T`${e.store.label}: 성공 ${e.store.memories - e.store.failures}건, 실패 ${e.store.failures}건` : e.error;
      tree.refresh();
      team.refresh();
      void ai.check();
      const at = `${e.store?.store_id} ${agent.me?.name}`;                          // 노하우 건수만 바뀐 경우는 다시 조회하지 않음
      if (at !== joined) { joined = at; void talk.reload(); }
    }));
  const timer = setInterval(() => void rec.flush(), 30_000);                      // 서버 복구 후 밀린 기록 전송
  ctx.subscriptions.push({ dispose: () => clearInterval(timer) });

  /** 이 PC 에 TeamCode 를 설치한 경우 그 주소를 기본값으로 표시. */
  const local = async () => {
    const at = "http://127.0.0.1:18000";
    try { return (await (await fetch(at, { signal: AbortSignal.timeout(1000) })).text()).includes("<title>TeamCode") ? at : ""; } catch { return ""; }
  };
  on("teamcode.connect", async () => {
    // 개발서버의 VS Code 에는 서버 주소가 미리 설정되어 키만 입력
    const fixed = vscode.workspace.getConfiguration("teamcode").get<string>("serverUrl", "");
    const url = fixed || await vscode.window.showInputBox({ title: T("TeamCode 서버 주소 (VPN 전용 서버는 VPN 연결 후 입력)"), value: gw.url || (await local()) || "https://teamcode.internal", ignoreFocusOut: true });
    if (!url) return;
    if (!fixed && !safeUrl(url) && await vscode.window.showWarningMessage(T("암호화하지 않은 연결(http)입니다. API 키와 코드가 네트워크에 그대로 전송됩니다."),
      { modal: true, detail: T("https 주소 사용 권장") }, T("계속")) !== T("계속")) return;
    const key = await vscode.window.showInputBox({ title: T("API 키"), password: true, ignoreFocusOut: true });
    if (!key) return;
    await gw.connect(url, key);
    if (duty.on) await duty.stop();
    await agent.refresh();
    await panel.show();
    const s = await ai.status().catch(() => undefined);
    if (s?.can_edit && !s.main.ready) void vscode.window.showWarningMessage(T("Team Code: 서버 연결 완료. 메인 AI 가 연결되지 않아 질문할 수 없음"), T("AI 연결 설정")).then(x => x && vscode.commands.executeCommand("teamcode.ai"));
    else void vscode.window.showInformationMessage(T("Team Code: 서버 연결 완료"));
  });
  on("teamcode.ai", () => ai.open());
  on("teamcode.ai.connect", () => ai.start());
  on("teamcode.know", async () => {
    const ed = vscode.window.activeTextEditor, text = await vscode.window.showInputBox({ title: T("노하우에 질문"), placeHolder: T("예: 정산 배치 잠금 오류를 어떻게 해결했지?"), value: ed && !ed.selection.isEmpty && ed.selection.isSingleLine ? ed.document.getText(ed.selection).slice(0, 200) : "" });
    if (text?.trim()) await panel.know(text.trim());
  });
  on("teamcode.language", async () => {
    const now = vscode.workspace.getConfiguration("teamcode").get<string>("language", "auto");
    const x = await vscode.window.showQuickPick([{ v: "auto", label: "Auto", description: T("VS Code 표시 언어와 동일") }, { v: "ko", label: "한국어" }, { v: "en", label: "English" }, { v: "ja", label: "日本語" }]
      .map(i => ({ ...i, label: `${i.v === now ? "$(check) " : ""}${i.label}` })), { title: T("화면과 AI 답변의 언어") });
    if (x && x.v !== now) await vscode.workspace.getConfiguration("teamcode").update("language", x.v, vscode.ConfigurationTarget.Global);
  });
  on("teamcode.newChat", async () => { agent.newChat(); await panel.openTab("ai"); });
  on("teamcode.compact", () => agent.compactNow());
  on("teamcode.mode", async () => {
    const about: Record<Mode, string> = { ask: T("수정안을 보고 수락한 것만 파일에 반영"), auto: T("수정안을 바로 파일에 반영. 명령 실행과 설정 파일 변경은 확인"), plan: T("파일을 바꾸지 않고 조사와 계획만 작성") };
    const m = await vscode.window.showQuickPick((Object.keys(MODES) as Mode[]).map(v => ({ label: MODES[v], description: about[v], v })), { title: T("작업 방식") });
    if (m) agent.setMode(m.v);
  });
  on("teamcode.history", async () => {
    const all = await agent.history.list(), q = vscode.window.createQuickPick<vscode.QuickPickItem & { v: (typeof all)[number] }>();
    if (!all.length) { void vscode.window.showInformationMessage(T("Team Code: 지난 대화 없음")); return; }
    const del = { iconPath: new vscode.ThemeIcon("trash"), tooltip: T("삭제") };
    const show = (list: typeof all) => { q.items = list.map(v => ({ label: `${v.id === agent.current ? "$(check) " : ""}${v.title}`, description: `${new Date(v.at).toLocaleString(lang)} · ${v.model}`, buttons: v.id === agent.current ? [] : [del], v })); };
    show(all);
    Object.assign(q, { title: T("지난 대화"), placeholder: T("열어서 이어가기. 이 PC 에만 보관, 최근 60개"), matchOnDescription: true });
    q.onDidTriggerItemButton(async e => { await agent.history.drop(e.item.v.id); show(await agent.history.list()); });
    q.onDidHide(() => q.dispose());
    q.onDidAccept(() => {
      const v = q.selectedItems[0]?.v;
      q.hide();
      if (v && v.id !== agent.current) void agent.open(v).then(() => panel.openTab("ai")).catch(e => vscode.window.showErrorMessage(`Team Code: ${(e as Error).message}`));
    });
    q.show();
  });
  on("teamcode.focus", async () => { await panel.show(); await panel.insert(""); });
  on("teamcode.talk", (room?: string) => panel.openTab("team", typeof room === "string" ? room : undefined));
  on("teamcode.share", () => panel.share());
  on("teamcode.mention", async (u?: vscode.Uri, more?: vscode.Uri[]) => {
    const ed = vscode.window.activeTextEditor, list = more?.length ? more : u instanceof vscode.Uri ? [u] : [];
    if (list.length && !(list.length === 1 && ed && !ed.selection.isEmpty && ed.document.uri.toString() === list[0].toString()))
      return panel.insert(list.slice(0, 10).map(x => pathMark(agent.guard().resolve(x.fsPath).rel || ".")).join(" ") + " ");
    if (!ed || ed.document.uri.scheme !== "file") throw new Error(T("파일을 열고 실행"));
    const s = ed.selection, { rel } = agent.guard().resolve(ed.document.uri.fsPath);
    return panel.insert(`${s.isEmpty ? pathMark(rel) : pathMark(rel, s.start.line + 1, s.end.line + (s.end.character || s.end.line === s.start.line ? 1 : 0))} `);
  });
  on("teamcode.model", async (want?: Model) => {
    if (agent.busy) throw new Error(T("진행 중인 작업이 끝난 뒤 변경"));
    let m = want?.name ? want : undefined;
    if (!m) {
      await agent.refresh();
      const admin = agent.me?.role === "admin", go = (label: string, run: () => Promise<void>) => ({ label, run, m: undefined });
      const list = agent.store!.models.map((m, i) => ({ label: `${m.name === agent.model?.name ? "$(check) " : ""}${m.model}`, description: [m.name, m.external ? T`외부 전송: ${m.provider}` : T("내부"), i ? "" : T("기본")].filter(Boolean).join(" · "), m, run: undefined }));
      if (!list.length && !admin) throw new Error(T("이 저장소에서 사용할 수 있는 AI 없음. 관리자에게 AI 연결 요청"));
      const x = await vscode.window.showQuickPick([...list, ...(admin ? [go(T("$(add) 연결된 서비스의 다른 모델 추가"), () => ai.add()), go(T("$(plug) 새 AI 서비스 연결"), () => ai.start())] : [])],
        { title: T("대화할 AI 모델"), placeHolder: T("제공 서비스가 다른 모델로 바꾸면 새 대화 시작"), matchOnDescription: true });
      if (!x) return;
      if (x.run) return x.run();
      m = x.m;
    }
    if (!m || m.name === agent.model?.name) return;
    if (m.external && (!agent.model?.external || agent.model.provider !== m.provider) && await vscode.window.showWarningMessage(T`${m.provider} 로 지시, 읽은 코드, 노하우가 전송됩니다.`,
      { modal: true, detail: T("전송 내용은 서버에 기록. 이 프로젝트에 허용된 서비스만 표시") }, T("사용")) !== T("사용")) return;
    agent.pick(m);
  });
  const need = () => {
    const ed = vscode.window.activeTextEditor;
    if (!ed || ed.selection.isEmpty) throw new Error(T("코드 선택 필요"));
  };
  on("teamcode.explain", () => { need(); return panel.submit(T("선택한 코드의 동작, 호출되는 곳, 주의할 점 설명")); });
  on("teamcode.fix", async () => {
    need();
    const text = await vscode.window.showInputBox({ title: T("선택한 코드를 어떻게 수정할까요?"), ignoreFocusOut: true });
    if (text) await panel.submit(T`선택한 코드 수정: ${text}`);
  });
  on("teamcode.tests", () => panel.submit(TESTS));
  on("teamcode.analyze", (uri: vscode.Uri) => {
    const { rel } = agent.guard().resolve(uri.fsPath);
    return panel.submit(T`${rel || T("열린 폴더 전체")} 분석: 역할, 구조, 주요 흐름, 다른 코드와의 관계, 주의할 점`);
  });
  on("teamcode.knowledge.refresh", () => tree.refresh());
  on("teamcode.knowledge.open", async (n: { memory: Memory }) => {
    const m = n.memory;
    const doc = await vscode.workspace.openTextDocument({ language: "markdown", content: T`# ${m.title}\n\n- 결과: ${m.outcome === "success" ? T("성공") : T("실패")}\n- 당시 모델: ${m.source_model ?? T("기록 없음")}\n- 작성: ${m.author_kind === "ai" ? "AI " : ""}${m.author ?? T("비공개")}\n- 참고 횟수: ${m.used}\n\n## 교훈${m.lesson_by ? T` (${m.lesson_by} 작성)` : ""}\n${m.lesson ?? T("요약 대기")}\n\n## 기록\n\n~~~\n${m.content}\n~~~\n` });
    await vscode.window.showTextDocument(doc, { preview: true });
  });
  on("teamcode.knowledge.find", async (id: number, title: string) => {
    const m = (await gw.call<Memory[]>("GET", `/api/memories?q=${encodeURIComponent(title)}`)).find(m => m.id === id);
    if (!m) throw new Error(T`노하우 #${id}: 삭제했거나 참고에서 제외한 노하우`);
    await vscode.commands.executeCommand("teamcode.knowledge.open", { memory: m });
  });
  on("teamcode.knowledge.delete", async (n: { memory: Memory }) => {
    if (await vscode.window.showWarningMessage(T`노하우 삭제: ${n.memory.title}`, { modal: true, detail: T("이후 작업에 참고하지 않음. 원본 작업 기록은 서버에 유지") }, T("삭제")) !== T("삭제")) return;
    await gw.call("DELETE", `/api/memories/${n.memory.id}`);
    await agent.refresh();
  });

  const act = async (n: { memory: Memory }, body: object) => { await gw.call("POST", `/api/memories/${n.memory.id}`, body); await agent.refresh(); };
  on("teamcode.knowledge.lesson", async (n: { memory: Memory }) => {
    const now = n.memory.lesson?.split("\n").find(l => LESSON.test(l))?.replace(LESSON, "").trim() ?? "";
    const text = await vscode.window.showInputBox({ title: T`교훈 수정: ${n.memory.title.slice(0, 80)}`, value: now, ignoreFocusOut: true });
    if (text?.trim()) await act(n, { action: "lesson", lesson: `교훈: ${text.trim()}` });
  });
  on("teamcode.knowledge.keep", (n: { memory: Memory }) => act(n, { action: "keep" }));
  on("teamcode.knowledge.retire", (n: { memory: Memory }) => act(n, { action: "retire" }));
  on("teamcode.knowledge.share", async (n: { memory: Memory }) => {
    const repos = await gw.call<{ name: string }[]>("GET", "/api/repos");
    const to = await vscode.window.showQuickPick(repos.map(r => r.name), { title: T("공유할 팀 저장소"), placeHolder: T("저장소 접근 권한이 있는 전원에게 제공") });
    if (to) { await gw.call("POST", `/api/memories/${n.memory.id}/share?repo=${encodeURIComponent(to)}`, {}); void vscode.window.showInformationMessage(T`Team Code: ${to} 저장소에 공유 완료`); }
  });
  on("teamcode.rule.add", async (n?: { memory: Memory }) => {
    const st = agent.store;
    if (!st) throw new Error(T("서버 연결 필요"));
    const lesson = n?.memory?.lesson?.split("\n").find(l => LESSON.test(l))?.replace(LESSON, "").trim() ?? "";
    const text = await vscode.window.showInputBox({ title: T("항상 지킬 규칙"), value: lesson, placeHolder: T("예: 입력값 오류는 IllegalStateException, 메시지는 'ORD-번호: 설명' 형식"), ignoreFocusOut: true });
    if (!text?.trim()) return;
    const to = await vscode.window.showQuickPick([
      ...st.modules.map(m => ({ label: T`팀: ${m.name}`, description: T`승인 ${m.owners.join(", ") || T("검토자")}`, scope: "module", target: m.id as number | null })),
      { label: st.repo ? T("저장소 전체") : T("이 폴더(개인)"), description: st.repo ? T("승인 검토자") : T("바로 적용"), scope: "repo", target: st.store_id },
      ...(st.project_id ? [{ label: T("프로젝트 전체"), description: T("승인 검토자"), scope: "project", target: st.project_id }] : []),
      { label: T("조직 공통"), description: T("승인 관리자"), scope: "org", target: null }], { title: T("적용 범위") });
    if (!to) return;
    const r = await gw.call<{ status: string }>("POST", "/api/rules", { scope: to.scope, target: to.target, text: text.trim(), memory_id: n?.memory?.id ?? null });
    void vscode.window.showInformationMessage(`Team Code: ${r.status === "active" ? T("규칙 적용 완료") : T("규칙 제안 완료. 승인 후 적용")}`);
    tree.refresh();
  });
  for (const a of ["approve", "retire"]) on(`teamcode.rule.${a}`, async (n: { rule: Rule }) => { await gw.call("POST", `/api/rules/${n.rule.id}/${a}`, {}); tree.refresh(); });

  on("teamcode.knowledge.add", async (draft?: { title?: string; text?: string }) => {
    const st = agent.store;
    if (!st) throw new Error(T("서버 연결 필요"));
    const title = await vscode.window.showInputBox({ title: T("노하우 제목 (어떤 상황인지)"), value: typeof draft?.title === "string" ? draft.title : "", placeHolder: T("예: 정산 배치가 월말에만 실패"), ignoreFocusOut: true });
    if (!title?.trim()) return;
    const text = await vscode.window.showInputBox({ title: T("원인과 해결 방법"), value: typeof draft?.text === "string" ? draft.text : "", placeHolder: T("예: 말일 계산에 고정값 30 사용. 달력 기준으로 변경"), ignoreFocusOut: true });
    if (!text?.trim()) return;
    const kind = await vscode.window.showQuickPick([{ label: T("성공한 방법"), v: "success" }, { label: T("실패한 방법 (반복 금지)"), v: "failure" }], { title: T("구분") });
    if (!kind) return;
    await gw.call("POST", "/api/memories", { store_id: st.store_id, title: title.trim(), text: text.trim(), outcome: kind.v, paths: [] });
    await agent.refresh();
  });

  // ── 팀원과 작업 ───────────────────────────────────────
  type T = { task: { id: string } };
  on("teamcode.team.refresh", () => team.refresh());
  on("teamcode.task.new", (_?: unknown, text?: string, talk?: number) => team.assign(typeof text === "string" ? text : "", typeof talk === "number" ? talk : undefined));
  on("teamcode.task.open", (n: T) => team.open(n.task.id));
  on("teamcode.task.approve", (n: T) => team.review(n.task.id, true));
  on("teamcode.task.reject", (n: T) => team.review(n.task.id, false));
  on("teamcode.task.cancel", (n: T) => team.cancel(n.task.id));
  on("teamcode.task.apply", async (n: T) => {
    const files = await team.apply(n.task.id);
    if (files.length) void vscode.window.showInformationMessage(T`Team Code: 파일 ${files.length}개에 적용. 확인 후 직접 커밋`);
  });
  // ── Secure Coding ─────────────────────────────────────
  on("teamcode.secure.fix", (u: vscode.Uri, f: Finding) => panel.submit(secure.prompt(u, f)));
  on("teamcode.secure.explain", (_: vscode.Uri, f: Finding) => secure.explain(f));
  on("teamcode.secure.ignore", (u: vscode.Uri, f: Finding, why?: string) => secure.ignore(u, f, why));
  on("teamcode.secure.scan", async (u?: vscode.Uri) => {
    const r = await secure.scan(u);
    void vscode.window.showInformationMessage(T`Team Code: 파일 ${r.files}개 점검. 높음 ${r.high}, 보통 ${r.medium}, 참고 ${r.low}건`, ...(r.high + r.medium + r.low ? [T("문제 목록 보기")] : []))
      .then(x => x && vscode.commands.executeCommand("workbench.actions.view.problems"));
    return r;
  });
  on("teamcode.member.start", () => duty.start());
  on("teamcode.member.stop", () => duty.stop());

  if (await gw.load()) void agent.refresh().then(() => {
    if (agent.me?.kind === "ai" && vscode.workspace.getConfiguration("teamcode").get("member.autoStart")) return duty.start();
  }).catch(e => log.warn((e as Error).message));
  else agent.notify({ type: "store", error: T("TeamCode 서버에 연결되지 않음") });
  return { agent, gw, rec, log, team, duty, secure, ai, talk, panel };                                                 // 자동 시험용
}
