import { fmtCoord, fmtDeg, fmtKnots, isMmsiTruncated, mmsiDisplay } from "../lib/ais_formatters.js";

export const TimelineBoardView = {
  name: "TimelineBoardView",
  props: { apiFetch: { type: Function, required: true } },
  data() {
    return { slots: [], draft: [], formal: [], formalTruncCount: 0, draftTruncCount: 0 };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    fmtCoord,
    fmtDeg,
    fmtKnots,
    isMmsiTruncated,
    mmsiDisplay,
    async reload() {
      const s = await this.apiFetch("/api/timeline/slots");
      if (s.ok) this.slots = s.items;
      const d = await this.apiFetch("/api/timeline/tracks?layer=draft");
      if (d.ok) this.draft = d.items;
      const f = await this.apiFetch("/api/timeline/tracks?layer=formal");
      if (f.ok) this.formal = f.items;
      this.formalTruncCount = this.formal.filter((r) => isMmsiTruncated(r.mmsi)).length;
      this.draftTruncCount = this.draft.filter((r) => isMmsiTruncated(r.mmsi)).length;
    },
  },
  template: `
  <div class="grid2">
    <div class="card">
      <h2>UTC 时隙册</h2>
      <table>
        <thead><tr><th>时隙</th><th>MMSI</th><th>类型</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="row in slots" :key="row.slot_key">
            <td>{{ row.slot_key }}</td>
            <td :class="{trunc: isMmsiTruncated(row.mmsi)}">{{ mmsiDisplay(row.mmsi) }}</td>
            <td>{{ row.message_type }}</td><td>{{ row.status }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="card">
      <h2>航迹分层</h2>
      <p v-if="formalTruncCount" class="badge warn">
        正式册含 {{ formalTruncCount }} 条截断 MMSI，判未成
      </p>
      <p v-else class="badge ok">正式册无截断 MMSI</p>
      <h3>正式</h3>
      <table>
        <thead><tr><th>MMSI</th><th>纬</th><th>经</th><th>速</th><th>向</th></tr></thead>
        <tbody>
          <tr v-for="(row,idx) in formal" :key="'f'+idx">
            <td :class="{trunc: isMmsiTruncated(row.mmsi)}">{{ mmsiDisplay(row.mmsi) }}</td>
            <td>{{ fmtCoord(row.latitude) }}</td>
            <td>{{ fmtCoord(row.longitude) }}</td>
            <td>{{ fmtKnots(row.sog_knots) }}</td>
            <td>{{ fmtDeg(row.cog_deg) }}</td>
          </tr>
        </tbody>
      </table>
      <h3>草稿</h3>
      <p v-if="draftTruncCount" class="badge warn">草稿含 {{ draftTruncCount }} 条截断 MMSI</p>
      <table>
        <thead><tr><th>MMSI</th><th>纬</th><th>经</th><th>UTC</th></tr></thead>
        <tbody>
          <tr v-for="(row,idx) in draft" :key="'d'+idx">
            <td :class="{trunc: isMmsiTruncated(row.mmsi)}">{{ mmsiDisplay(row.mmsi) }}</td>
            <td>{{ fmtCoord(row.latitude) }}</td>
            <td>{{ fmtCoord(row.longitude) }}</td>
            <td>{{ row.utc_label }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`,
};
