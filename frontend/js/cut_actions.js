export function buildCutBody(cut, sessionCode, streamId, hexBody) {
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
    // 深度炸弹复现：投喂台正文即样本；空正文时不臆造，由台面提示先载样本。
    return { session_code: sessionCode, hex_body: hexBody || "" };
  }
  return { session_code: sessionCode, hex_body: "424630320100" };
}