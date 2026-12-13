import { fmtCoord, fmtDeg, fmtKnots, isMmsiTruncated, mmsiDisplay } from "../lib/ais_formatters.js";

export const RadarPlotView = {
  name: "RadarPlotView",
  props: { apiFetch: { type: Function, required: true } },
  data() {
    return { items: [], policy: null, previewLine: "", decodeMsg: "", decoded: null, verdict: null };
  },
  async mounted() {
    await this.loadBoard();
  },
  methods: {
    fmtCoord,
    fmtDeg,
    fmtKnots,
    isMmsiTruncated,
    mmsiDisplay,
    async loadBoard() {
      const res = await this.apiFetch("/api/plot/board");
      if (res.ok) {
        this.items = res.items;
        this.policy = res.policy;
      }
    },
    async decodeOne() {
      const fd = new FormData();
      fd.append("line", this.previewLine);
      fd.append("strict_crc", "true");
      const res = await fetch("/api/decode/preview", { method: "POST", body: fd, credentials: "include" });
      const data = await res.json();
      if (!data.ok) {
        this.decodeMsg = data.message;
        this.decoded = null;
        this.verdict = data.verdict || null;
        return;
      }
      this.decodeMsg = "解码完成 · 位长齐套";
      this.decoded = data.decoded;
      this.verdict = data.verdict || null;
    },
  },
  template: `
  <div class="card">
    <h2>雷达绘图板</h2>
    <p v-if="policy">
      队列 {{ policy.count }} / 配额 {{ policy.quota }}
      <span class="badge" :class="policy.display_green ? 'ok' : 'warn'">
        {{ policy.display_green ? '可绘' : '超限' }}
      </span>
    </p>
    <table>
      <thead><tr><th>层</th><th>MMSI</th><th>纬</th><th>经</th><th>速</th><th>向</th></tr></thead>
      <tbody>
        <tr v-for="(row, idx) in items" :key="idx">
          <td>{{ row.layer }}</td>
          <td :class="{trunc: isMmsiTruncated(row.mmsi)}">{{ mmsiDisplay(row.mmsi) }}</td>
          <td>{{ fmtCoord(row.latitude) }}</td><td>{{ fmtCoord(row.longitude) }}</td>
          <td>{{ fmtKnots(row.sog_knots) }}</td><td>{{ fmtDeg(row.cog_deg) }}</td>
        </tr>
      </tbody>
    </table>
    <h3>单行解码预览</h3>
    <textarea v-model="previewLine" rows="3" style="width:100%"></textarea>
    <button class="primary" style="margin-top:0.5rem" @click="decodeOne">解码</button>
    <p class="muted">{{ decodeMsg }}</p>
    <p v-if="verdict" class="muted">
      MMSI 位长 {{ verdict.mmsi_field.present_bits }} / {{ verdict.mmsi_field.required_bits }}
      位 <span class="badge" :class="verdict.mmsi_field.ok ? 'ok' : 'warn'">
        {{ verdict.mmsi_field.ok ? '齐套' : '截断' }}
      </span>
    </p>
    <pre v-if="decoded" style="white-space:pre-wrap;font-size:0.85rem">{{ decoded }}</pre>
  </div>`,
};