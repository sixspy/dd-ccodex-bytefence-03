export function buildCutBody(cut, sessionCode, streamId) {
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
    return { session_code: sessionCode, hex_body: depthBombHex() };
  }
  return { session_code: sessionCode, hex_body: "424630320100" };
}

// 构造嵌套深度超过当班阈值(12)的 BF02 深度炸弹（每层一个 0x0002 嵌套）
function depthBombHex(depth = 18) {
  const enc = new TextEncoder();
  const pack = (tag, value) => {
    const head = new Uint8Array(6);
    const view = new DataView(head.buffer);
    view.setUint16(0, tag);
    view.setUint32(2, value.length);
    const out = new Uint8Array(head.length + value.length);
    out.set(head, 0);
    out.set(value, head.length);
    return out;
  };
  const merge = (a, b) => {
    const out = new Uint8Array(a.length + b.length);
    out.set(a, 0);
    out.set(b, a.length);
    return out;
  };
  let body = pack(0x0001, enc.encode('{"record_id":"BOMB-LEAF-03"}'));
  for (let i = 0; i < depth; i += 1) {
    body = pack(0x0002, body);
  }
  const header = merge(enc.encode("BF02"), new Uint8Array([1]));
  const frame = merge(header, pack(0x0002, body));
  return Array.from(frame)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}