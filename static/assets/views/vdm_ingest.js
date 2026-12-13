export const VdmIngestView = {
  name: "VdmIngestView",
  props: { apiFetch: { type: Function, required: true } },
  data() {
    return {
      sourceName: "岸台批测",
      strictCrc: true,
      uploadMsg: "",
      jobs: [],
      recentMsgs: [],
    };
  },
  async mounted() {
    await this.refresh();
  },
  methods: {
    async refresh() {
      const j = await this.apiFetch("/api/ingest/jobs");
      if (j.ok) this.jobs = j.items;
      const m = await this.apiFetch("/api/messages/recent");
      if (m.ok) this.recentMsgs = m.items;
    },
    async onFile(ev) {
      const file = ev.target.files?.[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("source_name", this.sourceName);
      fd.append("strict_crc", this.strictCrc ? "true" : "false");
      fd.append("file", file);
      const res = await fetch("/api/ingest/upload", { method: "POST", body: fd, credentials: "include" });
      const data = await res.json();
      if (data.ok) {
        const o = data.outcome;
        const rejected =
          o.mmsi_trunc_reject_count + o.payload_short_reject_count + o.mmsi_value_reject_count;
        this.uploadMsg =
          `作业 ${o.job_key} 成功 ${o.ok_count} 失败 ${o.fail_count}` +
          ` · 截断拒译 ${rejected} · 草稿增 ${o.draft_written} · 正式增 ${o.formal_written}`;
      } else {
        this.uploadMsg = data.message || "上传失败";
      }
      await this.refresh();
    },
  },
  template: `
  <div class="card">
    <h2>VDM 摄入信道</h2>
    <p class="muted">上传 fixtures 中的样例文本或岸台录波，经装甲还原与比特场抽取。</p>
    <div class="grid2">
      <div>
        <label>来源名称</label>
        <input v-model="sourceName" />
        <label style="margin-top:0.5rem;display:block">
          <input type="checkbox" v-model="strictCrc" /> 严格 NMEA 校验
        </label>
        <div style="margin-top:0.75rem">
          <input type="file" accept=".txt,text/plain" @change="onFile" />
        </div>
        <p v-if="uploadMsg" class="muted">{{ uploadMsg }}</p>
      </div>
      <div>
        <h3 style="margin-top:0">近期作业</h3>
        <table>
          <thead><tr><th>作业</th><th>行</th><th>成</th><th>败</th><th>截断拒译</th></tr></thead>
          <tbody>
            <tr v-for="j in jobs" :key="j.job_key">
              <td>{{ j.job_key }}</td><td>{{ j.line_count }}</td><td>{{ j.ok_count }}</td>
              <td>{{ j.fail_count }}</td><td>{{ j.trunc_reject_count }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    <h3>最新解码册</h3>
    <table>
      <thead><tr><th>序</th><th>信道</th><th>类型</th><th>MMSI</th><th>状态</th></tr></thead>
      <tbody>
        <tr v-for="row in recentMsgs" :key="row.id">
          <td>{{ row.seq_key }}</td><td>{{ row.channel }}</td><td>{{ row.message_type }}</td>
          <td>{{ row.mmsi }}</td><td>{{ row.status }}</td>
        </tr>
      </tbody>
    </table>
  </div>`,
};