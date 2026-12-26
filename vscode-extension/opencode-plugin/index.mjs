// OpenCode 안에서 실행. 파일·명령·노하우 도구를 Team Code 확장에 연결하고 OpenCode 기본 파일·명령 도구는 제외
// 제외 이유: 수락 전 원본 미변경, 비밀 파일 차단, EUC-KR 등 파일 인코딩 유지, 명령 승인을 확장이 담당
const DROP = ["read", "edit", "write", "patch", "glob", "grep", "shell", "question", "execute", "webfetch", "websearch"];
const READ_ONLY = new Set(["list_files", "read_file", "search_text", "find_references", "get_problems", "search_knowledge", "check_impact", "list_team", "read_team_messages"]);

export default {
  id: "teamcode",
  setup: async (ctx) => {
    const { relay, token, system, tools } = ctx.options;
    const headers = { "content-type": "application/json", authorization: `Bearer ${token}` };

    await ctx.tool.transform(t => {
      for (const name of DROP) t.remove(name);
      for (const { function: f } of tools)
        t.add({
          name: f.name, description: f.description, input: f.parameters,
          options: { codemode: false, permission: READ_ONLY.has(f.name) ? "teamcode_read" : "teamcode_write" },
          execute: async (args, call) => {
            const r = await fetch(`${relay}/tool`, { method: "POST", headers, signal: call.signal, timeout: false, body: JSON.stringify({ name: f.name, args, call: call.id, session: call.sessionID }) });
            const out = await r.json();
            if (!r.ok) throw new Error(out.error);
            return { content: out.text };
          },
        });
    });
    await ctx.session.hook("context", e => {
      for (const name of DROP) delete e.tools[name];
      const [first, ...rest] = e.system;                    // 첫 부분: OpenCode 기본 지시문(제외한 도구 설명 포함) → TeamCode 지시문으로 교체
      e.system = [{ ...first, text: system }, ...rest];
    });
    await ctx.session.hook("title", e => { e.result = "Team Code"; });       // 제목 생성용 모델 호출 생략
    await ctx.session.hook("model.request", e => { e.headers["x-teamcode-kind"] = e.kind; });
    await ctx.session.hook("retry", e => { if (e.attempt >= 2) e.decision = { retry: false }; });
  },
};
