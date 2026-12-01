function dashboard() {
  return {
    view: "inventory",
    devices: [],
    templates: [],
    tasks: [],
    refreshing: false,
    pushing: false,
    diffing: false,

    deviceForm: { 
      open: false, id: null, name: "", ip_address: "", platform: "aruba_os_s",
      ssh_port: 22, model: "", firmware_version: "", username: "", password: "",
      enable_secret: "", site: "", role: "", notes: "" 
    },

    push: { 
      deviceIds: [], source: "template", templateId: "", variables: {}, rawConfig: "",
      takeBackupFirst: true, dryRun: false, mode: "parallel", label: "", preview: "" 
    },

    diff: { deviceId: "", result: null },
    lastTask: null,

    async init() {
      try {
        await Promise.all([this.loadDevices(), this.loadTemplates(), this.loadTasks()]);
      } catch (e) {
        console.error("Dashboard init error:", e);
      }
    },

    // ---------- data loading ----------
    async loadDevices() {
      this.devices = (await api("/api/devices")) || [];
    },
    async loadTemplates() {
      this.templates = (await api("/api/templates")) || [];
    },
    async loadTasks() {
      this.tasks = (await api("/api/tasks")) || [];
    },

    // ---------- derived ----------
    get onlineCount() { return this.devices.filter(d => d.status === "online").length; },
    get offlineCount() { return this.devices.filter(d => d.status === "offline").length; },
    get unreachableCount() { return this.devices.filter(d => d.status === "unreachable").length; },
    get selectedTemplate() {
      return this.templates.find(t => t.id === this.push.templateId) || null;
    },

    ledClass(status) {
      return { online: "led-on", offline: "led-off", unreachable: "led-warn" }[status] || "led-unknown";
    },
    platformLabel(p) {
      return { aruba_os_s: "Aruba/HP OS-S", aruba_os_cx: "Aruba OS-CX" }[p] || p;
    },
    deviceName(id) {
      const d = this.devices.find(d => d.id === id);
      return d ? d.name : `#${id}`;
    },
    taskPillClass(status) {
      if (status === "completed") return "pill-ok";
      if (status === "failed" || status === "completed_with_errors") return "pill-bad";
      return "";
    },

    // ---------- device CRUD ----------
    openDeviceForm(device) {
      if (device) {
        this.deviceForm = { ...device, password: "", enable_secret: "" };
      } else {
        this.deviceForm = { 
          open: true, id: null, name: "", ip_address: "", platform: "aruba_os_s",
          ssh_port: 22, model: "", firmware_version: "", username: "", password: "",
          enable_secret: "", site: "", role: "", notes: "" 
        };
      }
      this.deviceForm.open = true;
    },
    async saveDevice() {
      try {
        const body = { ...this.deviceForm };
        delete body.open;
        const id = body.id;
        delete body.id;

        if (id) {
          if (!body.password) delete body.password;
          if (!body.enable_secret) delete body.enable_secret;
          await api(`/api/devices/${id}`, "PATCH", body);
        } else {
          await api("/api/devices", "POST", body);
        }
        this.deviceForm.open = false;
        await this.loadDevices();
      } catch (e) {
        alert("Failed to save device: " + e.message);
      }
    },
    async deleteDevice(d) {
      if (!confirm(`Delete ${d.name}? This also removes its stored backups.`)) return;
      try {
        await api(`/api/devices/${d.id}`, "DELETE");
        await this.loadDevices();
      } catch (e) {
        alert("Delete failed: " + e.message);
      }
    },
    async refreshStatus() {
      this.refreshing = true;
      try {
        await api("/api/devices/refresh-status", "POST");
        await this.loadDevices();
      } catch (e) {
        alert("Status refresh failed: " + e.message);
      } finally {
        this.refreshing = false;
      }
    },

    // ---------- push flow ----------
    openPushWithTemplate(t) {
      this.view = "push";
      this.push.source = "template";
      this.push.templateId = t.id;
      this.onTemplateSelect();
    },
    onTemplateSelect() {
      const t = this.selectedTemplate;
      this.push.variables = {};
      if (t && t.variables_spec) {
        for (const v of t.variables_spec) {
          this.push.variables[v.name] = v.default ?? "";
        }
      }
      this.push.preview = "";
    },
    async previewRender() {
      if (this.push.source === "raw") {
        this.push.preview = this.push.rawConfig;
        return;
      }
      if (!this.push.templateId) return;
      try {
        const res = await api("/api/templates/render-preview", "POST", {
          template_id: this.push.templateId, variables: this.push.variables,
        });
        this.push.preview = res ? res.rendered : "";
      } catch (e) {
        alert("Preview render failed: " + e.message);
      }
    },
    async submitPush() {
      if (this.push.deviceIds.length === 0) {
        alert("Select at least one device.");
        return;
      }
      this.pushing = true;
      try {
        const body = {
          label: this.push.label || "Untitled push",
          device_ids: this.push.deviceIds,
          mode: this.push.mode,
          dry_run: this.push.dryRun,
          take_backup_first: this.push.takeBackupFirst,
          variables: this.push.source === "template" ? this.push.variables : {},
        };
        if (this.push.source === "template") body.template_id = this.push.templateId;
        else body.raw_config = this.push.rawConfig;

        const task = await api("/api/tasks/push", "POST", body);
        this.lastTask = task;
        this.push.preview = task.rendered_preview || this.push.preview;
        await this.loadTasks();
      } catch (e) {
        alert("Push failed: " + e.message);
      } finally {
        this.pushing = false;
      }
    },

    // ---------- diff ----------
    async runDiff() {
      this.diffing = true;
      try {
        this.diff.result = await api("/api/backups/diff", "POST", { device_id: this.diff.deviceId });
      } catch (e) {
        alert("Diff failed: " + e.message);
      } finally {
        this.diffing = false;
      }
    },
  };
}

async function api(path, method = "GET", body = null) {
  const opts = { method, headers: {} };
  if (body) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}