// package.json 의 명령과 메뉴 생성. 명령·메뉴 이름을 바꿀 때는 이 파일만 수정하고 npm run build 실행
// VS Code 는 메뉴 이름을 VS Code 표시 언어로만 바꿀 수 있음 → 설정(teamcode.language)으로 고른 언어를 쓰기 위해 언어별 명령을 만들고 하나만 표시
import * as fs from "node:fs";

/** 명령, 아이콘, 한국어, 영어, 일본어 */
export const COMMANDS = [
  ["connect", "plug", "서버 연결", "Connect to Server", "サーバー接続"],
  ["ai", "settings-gear", "AI 연결 설정", "AI Connection Settings", "AI接続設定"],
  ["ai.connect", "plug", "새 AI 서비스 연결", "Connect a New AI Service", "新しいAIサービスを接続"],
  ["know", "lightbulb", "노하우에 질문", "Ask the Know-how", "ノウハウに質問"],
  ["newChat", "add", "새 대화", "New Conversation", "新しい会話"],
  ["explain", "", "선택 코드 설명", "Explain Selected Code", "選択コードの説明"],
  ["fix", "", "선택 코드 수정", "Change Selected Code", "選択コードの修正"],
  ["tests", "", "단위 테스트 만들기", "Write Unit Tests", "単体テストを作成"],
  ["analyze", "", "이 파일·폴더 분석", "Analyze This File or Folder", "このファイル・フォルダーを分析"],
  ["knowledge.refresh", "refresh", "노하우 새로고침", "Refresh Know-how", "ノウハウを更新"],
  ["knowledge.delete", "trash", "잘못된 노하우 삭제", "Delete Wrong Know-how", "誤ったノウハウを削除"],
  ["knowledge.open", "", "노하우 내용 보기", "Show Know-how", "ノウハウの内容を見る"],
  ["model", "server-process", "모델 선택", "Select Model", "モデルの選択"],
  ["rule.add", "law", "규칙 등록·제안", "Add or Propose a Rule", "ルールの登録・提案"],
  ["rule.approve", "check", "규칙 승인", "Approve Rule", "ルールを承認"],
  ["rule.retire", "close", "규칙 폐기", "Retire Rule", "ルールを廃止"],
  ["knowledge.lesson", "", "교훈 수정", "Edit Lesson", "教訓を修正"],
  ["knowledge.keep", "", "확인 완료", "Mark as Reviewed", "確認完了"],
  ["knowledge.retire", "", "참고 제외", "Exclude from Reference", "参照から除外"],
  ["knowledge.share", "", "팀 저장소로 공유", "Share to a Team Repository", "チームリポジトリに共有"],
  ["task.new", "hubot", "AI 팀원에게 맡기기", "Assign to AI Teammate", "AIメンバーに依頼"],
  ["team.refresh", "refresh", "팀원 새로고침", "Refresh Teammates", "メンバーを更新"],
  ["task.open", "", "작업 결과 보기", "Show Task Result", "タスクの結果を見る"],
  ["task.approve", "check", "작업 승인", "Approve Task", "タスクを承認"],
  ["task.reject", "close", "작업 반려", "Return Task", "タスクを差し戻し"],
  ["task.cancel", "circle-slash", "작업 취소", "Cancel Task", "タスクを取消"],
  ["task.apply", "git-pull-request-go-to-changes", "변경분을 이 폴더에 적용", "Apply Changes to This Folder", "変更をこのフォルダーに適用"],
  ["member.start", "debug-start", "AI 근무 시작", "Start AI Duty", "AI勤務開始"],
  ["member.stop", "debug-stop", "AI 근무 종료", "Stop AI Duty", "AI勤務終了"],
  ["knowledge.add", "edit", "노하우 직접 쓰기", "Write Know-how", "ノウハウを直接書く"],
  ["secure.fix", "", "안전하게 고치기 (AI)", "Fix Safely (AI)", "安全に修正 (AI)"],
  ["secure.explain", "", "보안 조언 자세히", "Security Advice Details", "セキュリティ助言の詳細"],
  ["secure.ignore", "", "보안 조언 예외로 표시", "Mark Security Advice as Exception", "セキュリティ助言を例外として表示"],
  ["secure.scan", "shield", "폴더 보안 점검", "Security Check of Folder", "フォルダーのセキュリティ点検"],
  ["history", "history", "지난 대화", "Past Conversations", "過去の会話"],
  ["mode", "", "작업 방식 변경", "Change Working Mode", "作業モードの変更"],
  ["compact", "", "대화 요약해 줄이기", "Summarize Conversation", "会話を要約して短縮"],
  ["focus", "", "대화 입력창으로 이동", "Go to Chat Input", "チャット入力欄へ移動"],
  ["mention", "mention", "대화에 추가", "Add to Conversation", "会話に追加"],
  ["talk", "comment-discussion", "팀 대화 열기", "Open Team Chat", "チームチャットを開く"],
  ["share", "live-share", "마지막 AI 답변을 팀에 공유", "Share Last AI Answer with Team", "最後のAI回答をチームに共有"],
  ["language", "", "언어 선택 (Language)", "Select Language (언어, 言語)", "言語の選択 (Language)"],
]
/** 명령 팔레트에 표시하지 않는 명령(목록의 메뉴에서만 사용)과 조건이 있는 명령. */
const HIDDEN = ["knowledge.delete", "knowledge.open", "analyze", "knowledge.lesson", "knowledge.keep", "knowledge.retire", "knowledge.share", "rule.approve", "rule.retire", "task.open", "task.approve", "task.reject", "task.cancel", "task.apply", "secure.fix", "secure.explain", "secure.ignore"];
const WHEN = {"member.start": "teamcode.kind == ai", "member.stop": "teamcode.kind == ai", "task.new": "teamcode.kind != ai", "ai.connect": "teamcode.kind != ai", "know": "teamcode.kind != ai", "ai": "teamcode.kind != ai", "talk": "teamcode.kind != ai", "share": "teamcode.kind != ai", "history": "teamcode.kind != ai"};
/** 메뉴 위치: 명령, 순서, 조건 */
const MENUS = {
  "editor/context": [
    {"submenu": "teamcode.editor", "group": "1_teamcode@1"},
    ["mention", "1_teamcode@2", "editorTextFocus && teamcode.kind != ai"],
  ],
  "teamcode.editor": [
    ["explain", "1@1"],
    ["fix", "1@2"],
    ["tests", "1@3"],
    ["task.new", "2@1", "teamcode.kind != ai"],
  ],
  "explorer/context": [
    ["analyze", "7_teamcode@1"],
    ["secure.scan", "7_teamcode@2"],
    ["mention", "7_teamcode@0", "teamcode.kind != ai"],
  ],
  "view/title": [
    ["newChat", "navigation@1", "view == teamcode.chat"],
    ["connect", "navigation@5", "view == teamcode.chat"],
    ["ai", "navigation@4", "view == teamcode.chat && teamcode.kind != ai"],
    ["knowledge.refresh", "navigation@1", "view == teamcode.knowledge"],
    ["model", "model@1", "view == teamcode.chat"],
    ["rule.add", "navigation@2", "view == teamcode.knowledge"],
    ["task.new", "navigation@1", "view == teamcode.team"],
    ["team.refresh", "navigation@2", "view == teamcode.team"],
    ["knowledge.add", "navigation@3", "view == teamcode.knowledge"],
    ["member.start", "navigation@0", "view == teamcode.chat && teamcode.kind == ai"],
    ["member.stop", "navigation@0", "view == teamcode.chat && teamcode.kind == ai"],
    ["ai", "navigation@3", "view == teamcode.team"],
    ["history", "navigation@2", "view == teamcode.chat && teamcode.kind != ai"],
  ],
  "view/item/context": [
    ["rule.add", "1@1", "view == teamcode.knowledge && viewItem =~ /^memory/"],
    ["knowledge.lesson", "1@2", "view == teamcode.knowledge && viewItem =~ /^memory/"],
    ["knowledge.keep", "1@3", "view == teamcode.knowledge && viewItem =~ /^memory/"],
    ["knowledge.share", "1@4", "view == teamcode.knowledge && viewItem == memory-folder"],
    ["knowledge.retire", "2@1", "view == teamcode.knowledge && viewItem =~ /^memory/"],
    ["knowledge.delete", "2@2", "view == teamcode.knowledge && viewItem =~ /^memory/"],
    ["rule.approve", "inline@1", "view == teamcode.knowledge && viewItem == rule-draft-own"],
    ["rule.retire", "inline@2", "view == teamcode.knowledge && viewItem =~ /^rule-.*-own$/"],
    ["task.new", "1@1", "view == teamcode.team && viewItem == member-ai"],
    ["task.approve", "inline@1", "view == teamcode.team && viewItem == task-review"],
    ["task.reject", "inline@2", "view == teamcode.team && viewItem == task-review"],
    ["task.apply", "1@1", "view == teamcode.team && viewItem =~ /^task-(review|approved)$/"],
    ["task.cancel", "1@2", "view == teamcode.team && viewItem == task-active"],
  ],
};

const LANGS = [["", "teamcode.lang != ko && teamcode.lang != ja"], [".ko", "teamcode.lang == ko"], [".ja", "teamcode.lang == ja"]], ORDER = { "": 3, ".ko": 2, ".ja": 4 };
const and = (...w) => w.filter(Boolean).join(" && ");
export function contributes() {
  const known = new Set(COMMANDS.map(c => c[0]));
  const each = f => LANGS.flatMap(([suffix, when]) => f(suffix, when));
  for (const n of [...HIDDEN, ...Object.keys(WHEN), ...Object.values(MENUS).flat().filter(Array.isArray).map(x => x[0])]) if (!known.has(n)) throw new Error(`없는 명령: ${n}`);
  return {
    commands: each(s => COMMANDS.map(c => ({ command: `teamcode.${c[0]}${s}`, title: c[ORDER[s]], category: "Team Code", ...(c[1] ? { icon: `$(${c[1]})` } : {}) }))),
    menus: {
      ...Object.fromEntries(Object.entries(MENUS).map(([at, items]) => [at, items.flatMap(x => Array.isArray(x) ? each((s, when) => [{ command: `teamcode.${x[0]}${s}`, when: and(x[2], when), group: x[1] }]) : [x])])),
      commandPalette: each((s, when) => COMMANDS.map(([c]) => ({ command: `teamcode.${c}${s}`, when: HIDDEN.includes(c) ? "false" : and(WHEN[c], when) }))),
    },
  };
}

/** package.json 갱신. 내용이 같으면 그대로 둠. */
export function write() {
  const file = new URL("package.json", import.meta.url), old = fs.readFileSync(file, "utf8"), p = JSON.parse(old);
  Object.assign(p.contributes, contributes());
  const text = JSON.stringify(p, null, 2) + "\n";
  if (text !== old) fs.writeFileSync(file, text);
}
