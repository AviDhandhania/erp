/* Web Worker for asynchronous client-side generic object counting (no external network calls). */

self.onmessage = function (e) {
	const msg = e.data || {};
	if (msg.type !== "count") return;
	const t0 = performance.now();
	try {
		const rgba = new Uint8ClampedArray(msg.buffer);
		const w = msg.width | 0;
		const h = msg.height | 0;
		const cfg = msg.config || {};
		const result = processFrame(rgba, w, h, cfg);
		result.inference_ms = Math.round((performance.now() - t0) * 100) / 100;
		result.type = "result";
		self.postMessage(result);
	} catch (err) {
		self.postMessage({
			type: "error",
			error: err && err.message ? err.message : String(err),
		});
	}
};

function processFrame(rgba, w, h, cfg) {
	const n = w * h;
	if (!n) {
		return { count: 0, instances: [], uncertain_regions: [], model_name: "Browser Worker (CPU)", backend: "CPU (Web Worker)" };
	}

	// 1. Grayscale + Otsu threshold
	const gray = new Uint8Array(n);
	const hist = new Int32Array(256);
	for (let i = 0, p = 0; i < n; i++, p += 4) {
		const g = (rgba[p] * 77 + rgba[p + 1] * 150 + rgba[p + 2] * 29) >> 8;
		gray[i] = g;
		hist[g]++;
	}

	let sum = 0;
	for (let i = 0; i < 256; i++) sum += i * hist[i];
	let sumB = 0;
	let wB = 0;
	let maxVar = -1;
	let thresh = 128;
	for (let t = 0; t < 256; t++) {
		wB += hist[t];
		if (wB === 0) continue;
		const wF = n - wB;
		if (wF === 0) break;
		sumB += t * hist[t];
		const mB = sumB / wB;
		const mF = (sum - sumB) / wF;
		const between = wB * wF * (mB - mF) * (mB - mF);
		if (between > maxVar) {
			maxVar = between;
			thresh = t;
		}
	}

	// Auto-detect polarity using border median
	let borderSum = 0;
	let borderCnt = 0;
	for (let x = 0; x < w; x++) {
		borderSum += gray[x] + gray[(h - 1) * w + x];
		borderCnt += 2;
	}
	for (let y = 0; y < h; y++) {
		borderSum += gray[y * w] + gray[y * w + (w - 1)];
		borderCnt += 2;
	}
	const lightBg = borderSum / Math.max(1, borderCnt) > thresh;

	const mask = new Uint8Array(n);
	for (let i = 0; i < n; i++) {
		mask[i] = lightBg ? (gray[i] < thresh ? 1 : 0) : (gray[i] > thresh ? 1 : 0);
	}

	// 2. Connected-component labeling (4-connected)
	const labels = new Int32Array(n);
	const queue = new Int32Array(n);
	const minArea = Math.max(16, Math.round(n * (cfg.min_area_ratio || 0.00015)));
	const maxArea = Math.round(n * (cfg.max_area_ratio || 0.25));
	const rawInstances = [];
	let nextLabel = 1;

	for (let i = 0; i < n; i++) {
		if (mask[i] !== 1 || labels[i] !== 0) continue;
		let head = 0;
		let tail = 0;
		queue[tail++] = i;
		labels[i] = nextLabel;

		let minX = w, maxX = 0, minY = h, maxY = 0;
		let sumX = 0, sumY = 0, area = 0;

		while (head < tail) {
			const idx = queue[head++];
			const y = (idx / w) | 0;
			const x = idx - y * w;
			area++;
			sumX += x;
			sumY += y;
			if (x < minX) minX = x;
			if (x > maxX) maxX = x;
			if (y < minY) minY = y;
			if (y > maxY) maxY = y;

			if (x > 0 && mask[idx - 1] === 1 && labels[idx - 1] === 0) {
				labels[idx - 1] = nextLabel;
				queue[tail++] = idx - 1;
			}
			if (x + 1 < w && mask[idx + 1] === 1 && labels[idx + 1] === 0) {
				labels[idx + 1] = nextLabel;
				queue[tail++] = idx + 1;
			}
			if (y > 0 && mask[idx - w] === 1 && labels[idx - w] === 0) {
				labels[idx - w] = nextLabel;
				queue[tail++] = idx - w;
			}
			if (y + 1 < h && mask[idx + w] === 1 && labels[idx + w] === 0) {
				labels[idx + w] = nextLabel;
				queue[tail++] = idx + w;
			}
		}

		nextLabel++;
		if (area >= minArea && area <= maxArea) {
			const bw = maxX - minX + 1;
			const bh = maxY - minY + 1;
			const fillRatio = area / Math.max(1, bw * bh);
			rawInstances.push({
				id: rawInstances.length + 1,
				bbox: [minX, minY, bw, bh],
				centroid: [Math.round((sumX / area) * 10) / 10, Math.round((sumY / area) * 10) / 10],
				area: area,
				confidence: Math.round(Math.min(0.98, 0.52 + 0.46 * fillRatio) * 1000) / 1000,
				manual: false,
			});
		}
	}

	// 3. Flag oversized blobs as uncertain/overlapping
	const uncertain = [];
	if (rawInstances.length >= 3) {
		const sortedAreas = rawInstances.map((r) => r.area).sort((a, b) => a - b);
		const med = sortedAreas[(sortedAreas.length / 2) | 0];
		for (const inst of rawInstances) {
			if (inst.area > med * 2.35) {
				uncertain.push({
					bbox: inst.bbox,
					reason: "Possible touching/overlapping objects",
					estimated_extra: Math.max(1, Math.round(inst.area / Math.max(1, med)) - 1),
				});
			}
		}
	}

	return {
		count: rawInstances.length,
		instances: rawInstances,
		uncertain_regions: uncertain,
		model_name: "Browser Worker (Otsu + CCL)",
		backend: cfg.webgpu ? "WebGPU-Ready / CPU Worker" : "CPU (Web Worker)",
	};
}
