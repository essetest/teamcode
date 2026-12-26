// 화면 언어: 한국어 원문을 열쇠로 영어·일본어 문구 선택. 원문에 없는 문구는 한국어 그대로 표시
// AI 에게 보내는 지시문과 도구 결과는 화면 문구가 아니므로 번역하지 않음
import type * as vs from "vscode";
import en from "../i18n/en.json";
import ja from "../i18n/ja.json";

export type Lang = "ko" | "en" | "ja";
const TABLES: Record<Lang, Record<string, string>> = { ko: {}, en, ja };

/** 설정값 → 실제 언어. auto 는 VS Code 표시 언어를 따르고, 한국어·일본어가 아니면 영어. */
export function langOf(setting: string | undefined, display: string): Lang {
  if (setting === "ko" || setting === "en" || setting === "ja") return setting;
  const d = display.toLowerCase().split("-")[0];
  return d === "ko" || d === "ja" ? d : "en";
}
function detect(): Lang {
  let v: typeof vs;
  try { v = require("vscode") as typeof vs; } catch { return "ko"; }             // 단위 시험: VS Code 밖에서 실행
  return langOf(v.workspace.getConfiguration("teamcode").get<string>("language"), v.env.language);
}
/** 창을 연 뒤에는 바뀌지 않음. 설정을 바꾸면 창을 다시 열어 전체 화면에 적용. */
export let lang: Lang = detect();
export const setLang = (l: Lang): void => { lang = l; };
export const table = (): Record<string, string> => TABLES[lang];

/** AI 에게 전달하는 답변 언어 지시. */
export const ANSWER = { ko: "한국어로 작성.", en: "Write in English (영어로 작성).", ja: "日本語で作成 (일본어로 작성)." }[lang];
/** 교훈 줄의 머리말. 서버의 기본 언어에 따라 다름. */
export const LESSON = /^(?:교훈|Lesson|教訓)\s*[:：]\s*/;

/** T("문구") 또는 T`문구 ${값}`. 번역문의 {0}, {1} 자리에 값을 넣음. */
export function T(s: string | TemplateStringsArray, ...v: unknown[]): string {
  if (typeof s === "string") return table()[s] ?? s;
  const key = s.reduce((a, x, i) => `${a}{${i - 1}}${x}`), text = table()[key];
  return text === undefined ? s.reduce((a, x, i) => a + String(v[i - 1]) + x) : text.replace(/\{(\d+)\}/g, (m, i) => (+i < v.length ? String(v[+i]) : m));
}
