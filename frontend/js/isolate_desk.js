import { bytesText, hexPreview, shortTime } from "./format.js";

export const IsolateDesk = {
  props: {
    drafts: { type: Array, default: () => [] },
    board: { type: Object, default: null },
    staged: { type: Array, default: () => [] },
  },
  emits: ["confirm-draft"],
  methods: {
    bytesText,
    hexPreview,
    shortTime,
    statusText(status) {
      if (status === "blocked") return "已拦（不得升正式）";
      if (status === "confirmed") return "已确认";
      return "待确认";
    },
    confirm(draft) {
      this.$emit("confirm-draft", draft);
    },
  },
  template: `
    <section class="desk-panel">
      <header class="panel-head">
        <h2>隔离草稿台</h2>
        <p v-if="board">隔离合计 {{ board.total }} 条</p>
      </header>
      <ul class="reason-board" v-if="board && board.by_reason">
        <li v-for="item in board.by_reason" :key="item.reason">
          {{ item.label }} × {{ item.count }}
        </li>
      </ul>
      <h3 class="sub-head">确认待办（超深样本确认也不升正式）</h3>
      <table class="registry-table" v-if="staged.length">
        <thead><tr><th>草稿</th><th>原因</th><th>状态</th><th>时间</th><th></th></tr></thead>
        <tbody>
          <tr v-for="c in staged" :key="c.id">
            <td class="num">#{{ c.draft_id }}</td>
            <td>{{ c.reason }}</td>
            <td>{{ statusText(c.status) }}</td>
            <td>{{ shortTime(c.staged_at) }}</td>
            <td>
              <button type="button" class="linkish" @click="confirm(c)">送达确认</button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">暂无确认待办</p>
      <table class="registry-table">
        <thead><tr><th>原因</th><th>会话</th><th>字节</th><th>预览</th><th>时间</th></tr></thead>
        <tbody>
          <tr v-for="d in drafts" :key="d.id">
            <td>{{ d.reason_label || d.reason }}</td>
            <td class="num">{{ d.session_code }}</td>
            <td>{{ bytesText(d.byte_len) }}</td>
            <td class="num">{{ hexPreview(d.hex_preview, 40) }}</td>
            <td>{{ shortTime(d.isolated_at) }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="!drafts.length" class="muted">暂无隔离草稿</p>
    </section>
  `,
};
