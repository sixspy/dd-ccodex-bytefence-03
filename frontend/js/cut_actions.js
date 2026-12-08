export function buildCutBody(cut, sessionCode, streamId, extra) {
  const base = { session_code: sessionCode, stream_id: streamId || "demo-stream" };
  if (cut === 10 || cut === 15) {
    if (cut === 15) {
      return {};
    }
    return { session_code: sessionCode };
  }
  if (cut === 12 || cut === 13) {
    return base;
  }
  if (cut === 14) {
    return { session_code: sessionCode, last_block: 3 };
  }
  if (cut === 2) {
    return { session_code: sessionCode, hex_body: "42414430" };
  }
  if (cut === 3) {
    // 深度炸弹：使用投喂台当前样本正文（默认载入 SMP-DEPTH-BOMB-03）
    return {
      session_code: sessionCode,
      stream_id: streamId || "depth-bomb-cut3",
      hex_body: extra?.hex_body || "424630320100",
    };
  }
  return { session_code: sessionCode, hex_body: "424630320100" };
}
