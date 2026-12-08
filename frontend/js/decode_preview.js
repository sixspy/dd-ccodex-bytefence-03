import { bytesText, hexPreview } from "./format.js";

export const DecodePreview = {
  props: {
    preview: { type: Object, default: null },
    depthResult: { type: Object, default: null },
    shiftPolicy: { type: Object, default: null },
    chunkBody: { type: String, default: "" },
    encoding: { type: String, default: "hex" },
  },
  emits: ["run-preview", "depth-probe", "oneshot"],
  methods: {
    bytesText,
    hexPreview,
    emitPreview() {
      this.$emit("run-preview");
    },
    emitDepthProbe() {
      this.$emit("depth-probe");
    },
    emitOneshot() {
      this.$emit("oneshot");
    },
  },
  template: `
    <section class="desk-panel">
      <header class="panel-head">
        <h2>解码预览</h2>
        <p>先预览 TLV 树与提取记录，再决定整包写入或继续流式投喂。超深树只做拒解演练，不硬啃出半棵树。</p>
      </header>
      <p class="policy-line" v-if="shiftPolicy">
        当班口径【{{ shiftPolicy.path }}】：{{ shiftPolicy.path_label }}。阈值 {{ shiftPolicy.max_depth }} 层。
      </p>
      <div class="preview-actions">
        <button type="button" @click="emitPreview">刷新预览</button>
        <button type="button" class="ghost" @click="emitDepthProbe">深度拒解演练</button>
        <button type="button" class="ghost" @click="emitOneshot">整包一次写入</button>
        <span class="num">正文 {{ hexPreview(chunkBody, 64) }}</span>
      </div>
      <div v-if="depthResult" class="depth-result">
        <p :class="depthResult.depth_bomb ? 'reject-line' : 'ok-line'">
          深度 {{ depthResult.depth_seen }} / 阈值 {{ depthResult.threshold }} ·
          {{ depthResult.depth_bomb ? '超阈拒解' : '阈内' }}
          {{ depthResult.reject_reason ? '（' + depthResult.reject_reason + '）' : '' }}
        </p>
        <p>正式记录册新增 {{ depthResult.official_records_added }} 条 ·
          隔离草稿 {{ depthResult.isolated_id ?? '无' }}
          {{ depthResult.staged ? '（已挂确认待办）' : '' }}</p>
      </div>
      <div v-if="preview" class="preview-body">
        <p v-if="!preview.ok" class="reject-line">拒解：{{ preview.reason }}（{{ bytesText(preview.byte_len || preview.raw_len) }}）</p>
        <template v-else>
          <p>版本 {{ preview.version }} · TLV {{ preview.tlv_count }} · 记录 {{ (preview.records || []).length }}</p>
          <ul class="tree-list">
            <li v-for="(node, idx) in preview.tree || []" :key="idx">
              <span class="num">{{ node.label }}</span> len={{ node.len }}
              <pre v-if="node.json" class="json-block">{{ JSON.stringify(node.json, null, 2) }}</pre>
            </li>
          </ul>
        </template>
      </div>
      <p v-else class="muted">尚无预览结果</p>
    </section>
  `,
};
