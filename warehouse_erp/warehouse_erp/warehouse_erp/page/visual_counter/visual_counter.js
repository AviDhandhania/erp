frappe.pages["visual-counter"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Visual Counter"),
		single_column: true,
	});
	wrapper._vc = new VisualCounterApp(page, wrapper);
};

frappe.pages["visual-counter"].on_page_hide = function (wrapper) {
	if (wrapper._vc) {
		wrapper._vc.stopCamera();
	}
};

class VisualCounterApp {
	constructor(page, wrapper) {
		this.page = page;
		this.wrapper = wrapper;
		this.stream = null;
		this.worker = null;
		this.timer = null;
		this.frozen = false;
		this.busy = false;
		this.instances = [];
		this.uncertainRegions = [];
		this.manualDelta = 0;
		this.removedCount = 0;
		this.reviewMode = "add"; // 'add' | 'remove'
		this.hasWebGPU = typeof navigator !== "undefined" && !!navigator.gpu;
		this.aiReady = false;

		this.renderLayout();
		this.bindEvents();
		this.initWorker();
		this.loadModelInfo();
	}

	renderLayout() {
		this.$root = $(`
			<div class="vc-container" style="padding:12px 0;">
				<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:12px; padding:10px 14px; background:#fff; border:1px solid var(--border-color); border-radius:8px;">
					<div style="display:flex; align-items:center; gap:10px;">
						<strong style="font-size:15px;">${__("Visual Counter")}</strong>
						<span id="vc-cam-status" class="indicator-pill gray">${__("Idle")}</span>
						<span id="vc-ai-badge" class="indicator-pill orange">${__("Checking AI Model...")}</span>
					</div>
					<div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
						<select id="vc-camera-select" class="form-control input-sm" style="width:210px;" disabled>
							<option value="">${__("Default Camera")}</option>
						</select>
						<button id="vc-start-btn" class="btn btn-primary btn-sm">${__("Start Camera")}</button>
						<button id="vc-stop-btn" class="btn btn-default btn-sm" disabled>${__("Stop Camera")}</button>
					</div>
				</div>

				<div style="display:grid; grid-template-columns:minmax(0, 1fr) 330px; gap:14px; align-items:start;">
					<div style="background:#111827; border-radius:8px; overflow:hidden; position:relative; min-height:420px; display:flex; align-items:center; justify-content:center; border:1px solid var(--border-color);">
						<video id="vc-video" autoplay playsinline muted style="width:100%; max-height:68vh; display:none; object-fit:contain;"></video>
						<canvas id="vc-overlay" style="width:100%; max-height:68vh; display:none; cursor:crosshair;"></canvas>
						<div id="vc-placeholder" style="color:#9ca3af; text-align:center; padding:32px;">
							<div style="font-size:15px; font-weight:600; margin-bottom:6px;">${__("Camera is Off")}</div>
							<div style="font-size:12.5px;">${__("Place objects in view and click Start Camera. All processing runs locally.")}</div>
						</div>
					</div>

					<div style="display:flex; flex-direction:column; gap:12px;">
						<div style="background:#fff; border:1px solid var(--border-color); border-radius:8px; padding:16px; text-align:center;">
							<div style="font-size:11.5px; text-transform:uppercase; letter-spacing:0.6px; color:var(--text-muted);">${__("Total Objects")}</div>
							<div id="vc-total-count" style="font-size:52px; font-weight:700; line-height:1.1; margin:6px 0; color:var(--text-color);">0</div>
							<div id="vc-edit-summary" style="font-size:11.5px; color:var(--text-muted); min-height:16px;"></div>
							<div style="display:flex; justify-content:center; gap:8px; margin-top:8px;">
								<button id="vc-minus-btn" class="btn btn-default btn-sm">-1</button>
								<button id="vc-plus-btn" class="btn btn-default btn-sm">+1</button>
								<button id="vc-edit-btn" class="btn btn-default btn-sm">${__("Set Count")}</button>
							</div>
						</div>

						<div style="background:#fff; border:1px solid var(--border-color); border-radius:8px; padding:12px; display:flex; flex-direction:column; gap:8px;">
							<div style="display:grid; grid-template-columns:1fr 1fr; gap:8px;">
								<button id="vc-capture-btn" class="btn btn-default btn-sm" disabled>${__("Capture Frame")}</button>
								<button id="vc-freeze-btn" class="btn btn-default btn-sm" disabled>${__("Freeze Preview")}</button>
								<button id="vc-recount-btn" class="btn btn-primary btn-sm" disabled>${__("Recount")}</button>
								<button id="vc-reset-btn" class="btn btn-default btn-sm">${__("Reset")}</button>
							</div>
							<div style="display:grid; grid-template-columns:1fr auto; gap:6px;">
								<button id="vc-save-sample-btn" class="btn btn-default btn-xs" disabled>${__("Save Training Sample")}</button>
								<button id="vc-clear-dataset-btn" class="btn btn-default btn-xs" title="${__("Remove saved training dataset")}">${__("Clear Dataset")}</button>
							</div>
							<div style="font-size:12px; color:var(--text-muted); border-top:1px solid var(--border-color); padding-top:8px;">
								<div>${__("Review click mode")}:
									<label style="margin-left:6px; font-weight:500;"><input type="radio" name="vc-mode" value="add" checked> ${__("Add")}</label>
									<label style="margin-left:8px; font-weight:500;"><input type="radio" name="vc-mode" value="remove"> ${__("Remove")}</label>
								</div>
								<div style="margin-top:4px; font-size:11px;">
									<span style="color:#0284c7;">■ AI</span> &nbsp;
									<span style="color:#6366f1;">■ OpenCV</span> &nbsp;
									<span style="color:#d97706;">┄ Uncertain</span> &nbsp;
									<span style="color:#16a34a;">● Manual</span>
								</div>
							</div>
						</div>

						<div style="background:#fff; border:1px solid var(--border-color); border-radius:8px; padding:12px; font-size:12.5px; display:flex; flex-direction:column; gap:6px;">
							<div><strong>${__("Processing")}:</strong> <span id="vc-proc-status">${__("Ready")}</span></div>
							<div><strong>${__("Inference Speed")}:</strong> <span id="vc-speed">-</span></div>
							<div><strong>${__("Active Model")}:</strong> <span id="vc-model-name">-</span></div>
							<div><strong>${__("Avg Confidence")}:</strong> <span id="vc-confidence">-</span></div>
							<div><strong>${__("Uncertain Regions")}:</strong> <span id="vc-uncertain">0</span></div>
							<div id="vc-warning-box" style="display:none; font-size:11.5px; color:#b45309; background:#fef3c7; padding:6px 8px; border-radius:4px;"></div>
							<div style="margin-top:4px; border-top:1px solid var(--border-color); padding-top:8px; display:flex; flex-direction:column; gap:6px;">
								<label style="margin:0;">${__("Recount Engine")}
									<select id="vc-engine" class="form-control input-xs" style="margin-top:2px;">
										<option value="onnx_instance_seg">${__("AI Instance Segmentation (ONNX)")}</option>
										<option value="opencv_watershed">${__("OpenCV Watershed (Fallback)")}</option>
										<option value="browser_worker">${__("Browser Web Worker (Fast Local)")}</option>
									</select>
								</label>
								<label style="margin:0;">${__("Capture Region")}
									<select id="vc-roi" class="form-control input-xs" style="margin-top:2px;">
										<option value="full">${__("Full Frame")}</option>
										<option value="tray80">${__("Center Tray ROI (80%)")}</option>
									</select>
								</label>
								<label style="margin:0;">${__("Live Interval (ms)")}
									<input id="vc-interval" type="number" class="form-control input-xs" value="450" min="150" max="3000" step="50" style="margin-top:2px;">
								</label>
							</div>
						</div>
					</div>
				</div>
			</div>
		`).appendTo(this.page.main);

		this.$video = this.$root.find("#vc-video");
		this.$canvas = this.$root.find("#vc-overlay");
		this.ctx = this.$canvas[0].getContext("2d");
	}

	bindEvents() {
		this.$root.find("#vc-start-btn").on("click", () => this.startCamera());
		this.$root.find("#vc-stop-btn").on("click", () => this.stopCamera());
		this.$root.find("#vc-camera-select").on("change", () => {
			if (this.stream) this.startCamera();
		});
		this.$root.find("#vc-capture-btn").on("click", () => this.captureFrame());
		this.$root.find("#vc-freeze-btn").on("click", () => this.toggleFreeze());
		this.$root.find("#vc-recount-btn").on("click", () => this.recountCurrentFrame());
		this.$root.find("#vc-reset-btn").on("click", () => this.resetCounts());
		this.$root.find("#vc-save-sample-btn").on("click", () => this.saveTrainingSample());
		this.$root.find("#vc-clear-dataset-btn").on("click", () => this.clearTrainingDataset());
		this.$root.find("#vc-plus-btn").on("click", () => { this.manualDelta++; this.updateCountDisplay(); });
		this.$root.find("#vc-minus-btn").on("click", () => { this.manualDelta--; this.updateCountDisplay(); });
		this.$root.find("#vc-edit-btn").on("click", () => this.promptManualCount());
		this.$root.find("input[name='vc-mode']").on("change", (e) => {
			this.reviewMode = e.target.value;
		});
		this.$canvas.on("click", (e) => this.handleCanvasClick(e));
		window.addEventListener("beforeunload", () => this.stopCamera());
	}

	initWorker() {
		if (typeof Worker === "undefined") return;
		this.worker = new Worker("/assets/warehouse_erp/js/visual_counter_worker.js");
		this.worker.onmessage = (e) => {
			this.busy = false;
			const msg = e.data || {};
			if (msg.type === "error") {
				this.setProcStatus(__("Error: {0}", [msg.error]));
				return;
			}
			if (msg.type === "result" && !this.frozen) {
				this.applyResult(msg);
			}
		};
	}

	loadModelInfo() {
		frappe.call({
			method: "warehouse_erp.visual_counter.get_model_info",
			callback: (r) => {
				if (!r.message) return;
				const models = r.message.models || [];
				const ai = models.find((m) => m.id === "onnx_instance_seg");
				this.aiReady = !!(ai && ai.ready);
				const $badge = this.$root.find("#vc-ai-badge");
				if (this.aiReady) {
					$badge.text(__("AI Model Ready")).attr("class", "indicator-pill green");
					this.$root.find("#vc-model-name").text(ai.name);
				} else {
					$badge.text(__("OpenCV Fallback (No AI Weights)")).attr("class", "indicator-pill orange");
					this.$root.find("#vc-model-name").text(__("OpenCV Distance-Watershed (Fallback)"));
				}
			},
		});
	}

	setCamStatus(label, color) {
		this.$root.find("#vc-cam-status").text(label).attr("class", `indicator-pill ${color}`);
	}

	setProcStatus(text) {
		this.$root.find("#vc-proc-status").text(text);
	}

	async startCamera() {
		if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
			this.setCamStatus(__("Unsupported"), "red");
			frappe.msgprint(__("This browser does not support webcam access (MediaDevices API)."));
			return;
		}
		this.stopCamera();
		try {
			const deviceId = this.$root.find("#vc-camera-select").val();
			const constraints = {
				video: deviceId ? { deviceId: { exact: deviceId }, width: { ideal: 1280 }, height: { ideal: 720 } } : { width: { ideal: 1280 }, height: { ideal: 720 } },
				audio: false,
			};
			this.stream = await navigator.mediaDevices.getUserMedia(constraints);
			const videoEl = this.$video[0];
			videoEl.srcObject = this.stream;
			await videoEl.play();

			this.stream.getVideoTracks().forEach((t) => {
				t.onended = () => {
					this.setCamStatus(__("Disconnected"), "orange");
					this.stopCamera();
				};
			});

			await this.populateCameras();
			this.frozen = false;
			this.$root.find("#vc-placeholder").hide();
			this.$canvas.show();
			this.$root.find("#vc-start-btn").prop("disabled", true);
			this.$root.find("#vc-stop-btn, #vc-capture-btn, #vc-freeze-btn, #vc-recount-btn, #vc-save-sample-btn, #vc-camera-select").prop("disabled", false);
			this.$root.find("#vc-freeze-btn").text(__("Freeze Preview"));
			this.setCamStatus(__("Live"), "green");
			this.scheduleLoop();
		} catch (err) {
			this.setCamStatus(__("Error"), "red");
			const msg = err && err.name === "NotAllowedError"
				? __("Camera permission denied. Please allow webcam access and try again.")
				: err && err.name === "NotFoundError"
				? __("No webcam device found.")
				: __("Could not start camera: {0}", [err && err.message ? err.message : err]);
			frappe.msgprint(msg);
		}
	}

	async populateCameras() {
		if (!navigator.mediaDevices.enumerateDevices) return;
		const devices = await navigator.mediaDevices.enumerateDevices();
		const cams = devices.filter((d) => d.kind === "videoinput");
		const $sel = this.$root.find("#vc-camera-select");
		const current = $sel.val();
		$sel.empty();
		cams.forEach((c, idx) => {
			$sel.append($("<option>").val(c.deviceId).text(c.label || __("Camera {0}", [idx + 1])));
		});
		if (current) $sel.val(current);
	}

	stopCamera() {
		if (this.timer) {
			clearTimeout(this.timer);
			this.timer = null;
		}
		if (this.stream) {
			this.stream.getTracks().forEach((t) => t.stop());
			this.stream = null;
		}
		this.$video[0].srcObject = null;
		this.$canvas.hide();
		this.$root.find("#vc-placeholder").show();
		this.$root.find("#vc-start-btn").prop("disabled", false);
		this.$root.find("#vc-stop-btn, #vc-capture-btn, #vc-freeze-btn, #vc-recount-btn, #vc-save-sample-btn, #vc-camera-select").prop("disabled", true);
		this.setCamStatus(__("Idle"), "gray");
	}

	scheduleLoop() {
		if (!this.stream || this.frozen) return;
		const interval = Math.max(150, cint(this.$root.find("#vc-interval").val() || 450));
		this.timer = setTimeout(() => {
			this.processLiveFrame();
			this.scheduleLoop();
		}, interval);
	}

	processLiveFrame() {
		if (this.busy || !this.stream || this.frozen) return;
		const videoEl = this.$video[0];
		if (!videoEl.videoWidth || !videoEl.videoHeight) return;

		const canvasEl = this.$canvas[0];
		if (canvasEl.width !== videoEl.videoWidth || canvasEl.height !== videoEl.videoHeight) {
			canvasEl.width = videoEl.videoWidth;
			canvasEl.height = videoEl.videoHeight;
		}
		this.ctx.drawImage(videoEl, 0, 0, canvasEl.width, canvasEl.height);

		if (this.worker) {
			this.busy = true;
			this.setProcStatus(__("Live Preview Detecting..."));
			const imgData = this.ctx.getImageData(0, 0, canvasEl.width, canvasEl.height);
			this.worker.postMessage(
				{
					type: "count",
					width: canvasEl.width,
					height: canvasEl.height,
					buffer: imgData.data.buffer,
					config: { webgpu: this.hasWebGPU },
				},
				[imgData.data.buffer]
			);
		}
		this.drawOverlay();
	}

	captureFrame() {
		if (!this.stream) return;
		this.frozen = true;
		this.$root.find("#vc-freeze-btn").text(__("Resume Preview"));
		this.setCamStatus(__("Captured"), "blue");
		this.recountCurrentFrame();
	}

	toggleFreeze() {
		if (!this.stream) return;
		this.frozen = !this.frozen;
		if (this.frozen) {
			this.$root.find("#vc-freeze-btn").text(__("Resume Preview"));
			this.setCamStatus(__("Frozen"), "blue");
			this.recountCurrentFrame();
		} else {
			this.$root.find("#vc-freeze-btn").text(__("Freeze Preview"));
			this.setCamStatus(__("Live"), "green");
			this.scheduleLoop();
		}
	}

	getSelectedRoi() {
		return this.$root.find("#vc-roi").val() === "tray80" ? [0.1, 0.1, 0.8, 0.8] : null;
	}

	recountCurrentFrame() {
		const canvasEl = this.$canvas[0];
		if (!canvasEl.width || !canvasEl.height) return;
		if (this.stream && !this.frozen) {
			this.ctx.drawImage(this.$video[0], 0, 0, canvasEl.width, canvasEl.height);
		}
		const engine = this.$root.find("#vc-engine").val();
		if (engine === "onnx_instance_seg" || engine === "opencv_watershed") {
			this.setProcStatus(engine === "onnx_instance_seg" ? __("Running AI Segmentation...") : __("Running OpenCV Watershed..."));
			const dataUrl = canvasEl.toDataURL("image/jpeg", 0.92);
			frappe.call({
				method: "warehouse_erp.visual_counter.count_frame",
				args: {
					image_data: dataUrl,
					model_id: engine,
					config: { roi: this.getSelectedRoi() },
				},
				callback: (r) => {
					if (r.message) this.applyResult(r.message);
				},
				error: () => this.setProcStatus(__("Server inference error")),
			});
		} else if (this.worker) {
			this.setProcStatus(__("Recounting in Browser..."));
			const imgData = this.ctx.getImageData(0, 0, canvasEl.width, canvasEl.height);
			this.worker.postMessage(
				{
					type: "count",
					width: canvasEl.width,
					height: canvasEl.height,
					buffer: imgData.data.buffer,
					config: { webgpu: this.hasWebGPU },
				},
				[imgData.data.buffer]
			);
		}
	}

	saveTrainingSample() {
		const canvasEl = this.$canvas[0];
		if (!canvasEl.width || !canvasEl.height) return;
		frappe.prompt(
			[
				{ fieldname: "session_name", fieldtype: "Data", label: __("Session Name"), default: "warehouse_tray_1", reqd: 1 },
				{ fieldname: "notes", fieldtype: "Data", label: __("Notes (e.g. touching buttons, glare)") },
			],
			(v) => {
				const dataUrl = canvasEl.toDataURL("image/png");
				frappe.call({
					method: "warehouse_erp.visual_counter.save_training_sample",
					args: { image_data: dataUrl, session_name: v.session_name, notes: v.notes || "" },
					callback: (r) => {
						if (r.message && r.message.saved) {
							frappe.show_alert({ message: __("Saved sample {0}", [r.message.filename]), indicator: "green" });
						}
					},
				});
			},
			__("Save Training Dataset Sample"),
			__("Save")
		);
	}

	clearTrainingDataset() {
		frappe.prompt(
			[
				{
					fieldname: "session_name",
					fieldtype: "Data",
					label: __("Session Name (leave blank to remove ALL sessions)"),
					description: __("Removes saved raw training images before training."),
				},
			],
			(v) => {
				frappe.call({
					method: "warehouse_erp.visual_counter.clear_training_dataset",
					args: { session_name: v.session_name || "" },
					callback: (r) => {
						if (r.message && r.message.cleared) {
							frappe.show_alert({
								message: __("Removed {0} training session(s).", [r.message.removed_sessions || 0]),
								indicator: "orange",
							});
						}
					},
				});
			},
			__("Clear Training Dataset"),
			__("Remove")
		);
	}

	applyResult(res) {
		this.instances = res.instances || [];
		this.uncertainRegions = res.uncertain_regions || [];
		this.manualDelta = 0;
		this.removedCount = 0;
		this.setProcStatus(__("Ready"));
		this.$root.find("#vc-speed").text(`${res.inference_ms || 0} ms (${res.backend || "CPU"})`);
		if (res.model_name) {
			const ver = res.model_version ? ` v${res.model_version}` : "";
			this.$root.find("#vc-model-name").text(`${res.model_name}${ver}`);
		}
		if (this.instances.length) {
			const avgConf = this.instances.reduce((acc, i) => acc + (i.confidence || 0), 0) / this.instances.length;
			this.$root.find("#vc-confidence").text(`${Math.round(avgConf * 100)}%`);
		} else {
			this.$root.find("#vc-confidence").text("-");
		}
		this.$root.find("#vc-uncertain").text(this.uncertainRegions.length);

		const $warn = this.$root.find("#vc-warning-box");
		if (res.warnings && res.warnings.length) {
			$warn.text(res.warnings.join(" ")).show();
		} else {
			$warn.hide();
		}
		this.updateCountDisplay();
		this.drawOverlay();
	}

	drawOverlay() {
		const ctx = this.ctx;
		const canvasEl = this.$canvas[0];
		if (!ctx || !canvasEl.width) return;
		if (this.stream && !this.frozen) {
			ctx.drawImage(this.$video[0], 0, 0, canvasEl.width, canvasEl.height);
		}

		const roi = this.getSelectedRoi();
		if (roi) {
			ctx.save();
			ctx.setLineDash([8, 6]);
			ctx.strokeStyle = "rgba(255,255,255,0.65)";
			ctx.lineWidth = 2;
			ctx.strokeRect(
				roi[0] * canvasEl.width,
				roi[1] * canvasEl.height,
				roi[2] * canvasEl.width,
				roi[3] * canvasEl.height
			);
			ctx.restore();
		}

		for (const inst of this.instances) {
			const [x, y, w, h] = inst.bbox || [0, 0, 0, 0];
			const stroke = inst.manual ? "#16a34a" : inst.uncertain ? "#d97706" : inst.source === "ai" ? "#0284c7" : "#6366f1";
			const fill = inst.manual
				? "rgba(22, 163, 74, 0.22)"
				: inst.uncertain
				? "rgba(217, 119, 6, 0.22)"
				: inst.source === "ai"
				? "rgba(2, 132, 199, 0.22)"
				: "rgba(99, 102, 241, 0.16)";

			ctx.strokeStyle = stroke;
			ctx.fillStyle = fill;
			ctx.lineWidth = 2;
			if (inst.contour && inst.contour.length >= 3) {
				ctx.beginPath();
				ctx.moveTo(inst.contour[0][0], inst.contour[0][1]);
				for (let i = 1; i < inst.contour.length; i++) {
					ctx.lineTo(inst.contour[i][0], inst.contour[i][1]);
				}
				ctx.closePath();
				ctx.fill();
				ctx.stroke();
			} else {
				ctx.fillRect(x, y, w, h);
				ctx.strokeRect(x, y, w, h);
			}

			const [cx, cy] = inst.centroid || [x + w / 2, y + h / 2];
			ctx.fillStyle = stroke;
			ctx.beginPath();
			ctx.arc(cx, cy, 4, 0, Math.PI * 2);
			ctx.fill();
		}

		ctx.save();
		ctx.setLineDash([6, 4]);
		ctx.strokeStyle = "#f59e0b";
		ctx.lineWidth = 2;
		for (const reg of this.uncertainRegions) {
			const [rx, ry, rw, rh] = reg.bbox || [0, 0, 0, 0];
			ctx.strokeRect(rx, ry, rw, rh);
		}
		ctx.restore();
	}

	handleCanvasClick(e) {
		const canvasEl = this.$canvas[0];
		if (!canvasEl.width) return;
		const rect = canvasEl.getBoundingClientRect();
		const x = ((e.clientX - rect.left) / rect.width) * canvasEl.width;
		const y = ((e.clientY - rect.top) / rect.height) * canvasEl.height;

		if (this.reviewMode === "remove") {
			const idx = this.instances.findIndex((inst) => {
				const [bx, by, bw, bh] = inst.bbox || [0, 0, 0, 0];
				return x >= bx && x <= bx + bw && y >= by && y <= by + bh;
			});
			if (idx >= 0) {
				this.instances.splice(idx, 1);
				this.removedCount++;
				this.updateCountDisplay();
				this.drawOverlay();
			}
		} else {
			this.instances.push({
				id: this.instances.length + 1,
				bbox: [Math.round(x - 10), Math.round(y - 10), 20, 20],
				centroid: [Math.round(x), Math.round(y)],
				area: 400,
				confidence: 1.0,
				mask_quality: 1.0,
				manual: true,
				source: "manual",
			});
			this.updateCountDisplay();
			this.drawOverlay();
		}
	}

	promptManualCount() {
		const current = Math.max(0, this.instances.length + this.manualDelta);
		frappe.prompt(
			[{ fieldname: "count", fieldtype: "Int", label: __("Verified Count"), default: current, reqd: 1 }],
			(v) => {
				this.manualDelta = Math.max(0, cint(v.count)) - this.instances.length;
				this.updateCountDisplay();
			},
			__("Set Manual Count"),
			__("Apply")
		);
	}

	updateCountDisplay() {
		const total = Math.max(0, this.instances.length + this.manualDelta);
		this.$root.find("#vc-total-count").text(total);
		const manualAdded = this.instances.filter((i) => i.manual).length;
		const parts = [];
		if (manualAdded) parts.push(`+${manualAdded} added`);
		if (this.removedCount) parts.push(`-${this.removedCount} removed`);
		if (this.manualDelta) parts.push(`${this.manualDelta > 0 ? "+" : ""}${this.manualDelta} adjusted`);
		this.$root.find("#vc-edit-summary").text(parts.join(" · "));
	}

	resetCounts() {
		this.instances = [];
		this.uncertainRegions = [];
		this.manualDelta = 0;
		this.removedCount = 0;
		this.$root.find("#vc-uncertain").text("0");
		this.$root.find("#vc-speed").text("-");
		this.$root.find("#vc-confidence").text("-");
		this.$root.find("#vc-warning-box").hide();
		this.updateCountDisplay();
		this.drawOverlay();
	}
}
