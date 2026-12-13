import { isMmsiTruncated, mmsiDisplay } from "../lib/ais_formatters.js";

export const BitregistryShelfView = {
  name: "BitregistryShelfView",
  props: { apiFetch: { type: Function, required: true } },
  data() {
    return { faults: [], registry: [], stats: null, guard: null, probe: null, probeMsg: "" };
  },
  async mounted() {
    const f = await this.apiFetch("/api/bitregistry/faults");
    if (f.ok) this.faults = f.items;
    const r = await this.apiFetch("/api/fields/registry?limit=24");
    if (r.ok) {
      this.registry = r.items;
      this.stats = r.stats;
      this.guard = r.guard;
    }
    await this.loadProbe();
  },
  methods: {
    isMmsiTruncated,
    mmsiDisplay,
    async loadProbe() {
      const p = await this.apiFetch("/api/fields/mmsi-probe");
      if (!p.ok) {
        this.probeMsg = p.message || "位长对照不可用";
        return;
      }
      this.probe = p;
      this.probeMsg = "";
    },
  },
  template: `
  <div class="grid2">
    <div class="card">
      <h2>比特场登记 · 畸形切口</h2>
      <table>
        <thead><tr><th>#</th><th>登记带</th><th>标题</th><th>接线</th><th>口径</th></tr></thead>
        <tbody>
          <tr v-for="row in faults" :key="row.slug">
            <td>{{ row.cut_id }}</td>
            <td>0x{{ row.field_reg_id.toString(16).toUpperCase() }}</td>
            <td>{{ row.title }}</td>
            <td>{{ row.wired ? '已接' : '空桩' }}</td>
            <td class="muted">{{ row.policy || '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="card">
      <h2>船舶 MMSI 比特场对照</h2>
      <div v-if="guard" class="guard-panel">
        <p class="muted">
          登记口径：<strong>{{ guard.policy }}</strong> ·
          第 {{ guard.field.bit_start }}–{{ guard.field.bit_end }} 比特 ·
          固定 {{ guard.field.bit_length }} 位
        </p>
        <p class="muted">{{ guard.field.doc }}</p>
      </div>
      <div v-if="probe" class="probe-box">
        <p>
          样本 {{ probe.sample }} · 截断帧
          <span class="badge" :class="probe.display_green ? 'ok' : 'warn'">
            {{ probe.display_green ? '位长齐套' : '截断' }}
          </span>
        </p>
        <p class="muted">
          MMSI 实有 {{ probe.verdict.mmsi_field.present_bits }} /
          {{ probe.verdict.mmsi_field.required_bits }} 位
          （缺 {{ probe.verdict.mmsi_field.shortfall_bits }} 位）
        </p>
        <p class="muted" v-if="probe.reject_message">{{ probe.reject_message }}</p>
        <pre class="muted" style="white-space:pre-wrap;font-size:0.8rem">{{ probe.line }}</pre>
      </div>
      <p class="muted" v-else>{{ probeMsg }}</p>
      <h3>登记表抽样</h3>
      <p class="muted" v-if="stats">共 {{ stats.row_count }} 槽 · 类型 {{ stats.message_types.join(', ') }}</p>
      <table>
        <thead><tr><th>键</th><th>类型</th><th>槽</th><th>标签</th></tr></thead>
        <tbody>
          <tr v-for="row in registry" :key="row.field_key">
            <td>{{ row.field_key }}</td><td>{{ row.message_type === null ? '通用' : row.message_type }}</td>
            <td>{{ row.slot_index === null ? '—' : row.slot_index }}</td><td>{{ row.label_cn }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`,
};
