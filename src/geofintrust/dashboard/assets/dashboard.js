/* GeoFinTrust Phase 10 Offline Investigation Dashboard Script
 * Strict offline execution: uses embedded JSON payload or same-origin /v1/dashboard endpoints;
 * zero external requests, zero phantom markers, safe DOM textContent rendering, and logout state wipe.
 */
(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const state = {
    baseMap: null,
    caseQueue: [],
    replayBundle: null,
    readerSnapshot: null,
    requestId: 0,
    minimalExport: null,
    stepIndex: 0,
    selectedEvidenceId: null,
    playTimer: null,
    zoom: 1.0,
    cspViolations: 0,
    loggedOut: false,
    layers: {
      boundaries: true,
      roads: true,
      places: true,
      physical: true,
      network: true,
      relations: true,
    },
  };

  document.addEventListener("securitypolicyviolation", function (event) {
    state.cspViolations += 1;
    const el = document.getElementById("gft-policy-status");
    if (el) {
      const directive = event.effectiveDirective;
      const blocked = directive === "style-src-elem" && event.blockedURI === "inline"
        ? "Inline style blocked"
        : "Resource blocked";
      el.hidden = false;
      el.textContent = blocked + " · " + directive + " · Total: " + state.cspViolations;
    }
  });

  function clearEl(el) {
    while (el && el.firstChild) {
      el.removeChild(el.firstChild);
    }
  }

  function h(tag, attrs, text) {
    const el = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        el.setAttribute(k, String(attrs[k]));
      });
    }
    if (text !== undefined && text !== null) {
      el.textContent = String(text);
    }
    return el;
  }

  function svgEl(tag, attrs, text) {
    const el = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        el.setAttribute(k, String(attrs[k]));
      });
    }
    if (text !== undefined && text !== null) {
      el.textContent = String(text);
    }
    return el;
  }

  function makeProjector(bbox, width, height, pad) {
    const midLatRad = (((bbox.min_latitude + bbox.max_latitude) / 2.0) * Math.PI) / 180.0;
    const cosLat = Math.cos(midLatRad);
    const spanX = (bbox.max_longitude - bbox.min_longitude) * cosLat;
    const spanY = bbox.max_latitude - bbox.min_latitude;
    const availW = width - pad * 2;
    const availH = height - pad * 2;
    const scale = Math.min(availW / spanX, availH / spanY);
    const offsetX = pad + (availW - spanX * scale) / 2.0;
    const offsetY = pad + (availH - spanY * scale) / 2.0;
    const metersPerDegLat = 111320.0;
    return {
      project: function (lon, lat) {
        const x = offsetX + (lon - bbox.min_longitude) * cosLat * scale;
        const y = offsetY + (bbox.max_latitude - lat) * scale;
        return [Number(x.toFixed(2)), Number(y.toFixed(2))];
      },
      metersToPixels: function (meters) {
        return Math.max(4, (meters / metersPerDegLat) * scale);
      },
    };
  }

  function ringsToPath(multipolygon, proj) {
    const parts = [];
    multipolygon.forEach(function (poly) {
      poly.forEach(function (ring) {
        ring.forEach(function (pt, idx) {
          const xy = proj.project(pt[0], pt[1]);
          parts.push((idx === 0 ? "M" : "L") + xy[0] + " " + xy[1]);
        });
        parts.push("Z");
      });
    });
    return parts.join(" ");
  }

  function lineToPath(coords, proj) {
    if (!coords || coords.length < 2) return "";
    return coords
      .map(function (pt, idx) {
        const xy = proj.project(pt[0], pt[1]);
        return (idx === 0 ? "M" : "L") + xy[0] + " " + xy[1];
      })
      .join(" ");
  }

  function activeSnapshot() {
    if (!state.replayBundle) return state.readerSnapshot;
    const steps = state.replayBundle.slider_steps;
    const idx = Math.max(0, Math.min(state.stepIndex, steps.length - 1));
    return steps[idx];
  }

  // The UTC contract accepts six fractional digits. Date.parse truncates to milliseconds.
  function cutoffKey(value) {
    if (typeof value !== "string") return null;
    const match = /^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,6}))?(?:Z|\+00:00)$/.exec(value);
    if (!match) return null;
    const second = new Date(match[1] + "Z");
    if (!Number.isFinite(second.getTime()) || second.toISOString().slice(0, 19) !== match[1]) return null;
    return match[1] + "." + (match[2] || "").padEnd(6, "0");
  }

  function formatAmount(minor, currency) {
    if (minor === null || minor === undefined) return "—";
    if (!currency) return "—";
    if (currency === "JPY") return String(minor) + " JPY";
    return Math.floor(minor / 100) + "." + String(minor % 100).padStart(2, "0") + " " + currency;
  }

  function formatFinding(value) {
    if (value === null || value === undefined) return "Unknown";
    return value ? "Yes" : "No";
  }

  function updateViewBox() {
    const svg = document.getElementById("gft-map-svg");
    if (!svg) return;
    const w = 900 / state.zoom;
    const hVal = 560 / state.zoom;
    const x = (900 - w) / 2.0;
    const y = (560 - hVal) / 2.0;
    svg.setAttribute("viewBox", [x.toFixed(1), y.toFixed(1), w.toFixed(1), hVal.toFixed(1)].join(" "));
  }

  function renderCaseQueue() {
    if (state.loggedOut) return;
    const box = document.getElementById("gft-case-list");
    if (!box) return;
    clearEl(box);
    const sortSel = document.getElementById("gft-case-sort");
    const sortBy = sortSel ? sortSel.value : "time";
    const current = activeSnapshot();
    const cutoff = current && cutoffKey(current.as_of);
    const latest = new Map();
    state.caseQueue.forEach(function (item) {
      const rowTime = cutoffKey(item.as_of);
      if (!rowTime) return;
      if (state.replayBundle && (!cutoff || rowTime > cutoff)) return;
      const previous = latest.get(item.case_id);
      if (!previous || rowTime > cutoffKey(previous.as_of)) latest.set(item.case_id, item);
    });
    if (state.replayBundle && sortSel) sortSel.disabled = latest.size < 2;
    const sorted = Array.from(latest.values()).sort(function (a, b) {
      if (sortBy === "severity") return b.severity_rank - a.severity_rank;
      if (sortBy === "evidence_quality") return a.evidence_quality_rank - b.evidence_quality_rank;
      return (cutoffKey(b.latest_event_at) || "").localeCompare(cutoffKey(a.latest_event_at) || "");
    });
    if (!sorted.length) {
      box.appendChild(h("div", { class: "gft-status-box" }, current ? "No cases available at this cutoff." : "No cases in the authorized queue."));
      return;
    }
    sorted.forEach(function (c) {
      const active = current && current.case_id === c.case_id;
      const row = h("div", { role: "listitem" });
      const btn = h(state.replayBundle ? "div" : "button", { class: "gft-btn" });
      if (active) btn.setAttribute("aria-current", "true");
      if (!state.replayBundle) {
        btn.type = "button";
        btn.addEventListener("click", function () { openReaderCase(c); });
      }
      btn.appendChild(h("div", null, c.case_id + " · " + c.severity.toUpperCase()));
      btn.appendChild(
        h(
          "div",
          { class: "gft-meta-line" },
          "Transfer: " + c.transfer_status + " · Quality: " + c.evidence_quality + " · Gaps: " + c.unresolved_gap_count
        )
      );
      row.appendChild(btn);
      box.appendChild(row);
    });
  }

  function renderMap(snap) {
    const svg = document.getElementById("gft-map-svg");
    const meta = document.getElementById("gft-map-meta");
    const attrBar = document.getElementById("gft-attribution-bar");
    const inset = document.getElementById("gft-international-inset");
    const tblBody = document.getElementById("gft-map-table-body");
    if (!svg || !state.baseMap) return;
    clearEl(svg);
    if (tblBody) clearEl(tblBody);

    const bm = state.baseMap;
    if (meta) {
      meta.textContent = "Dataset: " + bm.dataset_version_id + " · CRS: " + bm.crs + " · Coarse Role-Filtered View";
    }
    if (attrBar) {
      attrBar.textContent = (bm.attributions || []).join(" | ");
    }

    const proj = makeProjector(bm.coverage_bbox, 900, 560, 24);

    if (state.layers.boundaries) {
      const gBnd = svgEl("g", { id: "layer-boundaries" });
      (bm.boundaries || []).forEach(function (b) {
        const isCore = b.region_role === "core_city";
        const path = svgEl("path", {
          d: ringsToPath(b.multipolygon_coordinates, proj),
          fill: isCore ? "rgba(56, 189, 248, 0.16)" : "rgba(148, 163, 184, 0.08)",
          stroke: isCore ? "#38bdf8" : "#64748b",
          "stroke-width": isCore ? "1.6" : "0.8",
        });
        path.appendChild(svgEl("title", null, b.name + " (" + b.boundary_code + ")"));
        gBnd.appendChild(path);
        const cxy = proj.project(b.centroid.longitude, b.centroid.latitude);
        gBnd.appendChild(
          svgEl(
            "text",
            {
              x: cxy[0],
              y: cxy[1],
              fill: isCore ? "#e0f2fe" : "#94a3b8",
              "font-size": isCore ? "12" : "8.5",
              "font-weight": isCore ? "700" : "500",
              "text-anchor": "middle",
            },
            b.name
          )
        );
      });
      svg.appendChild(gBnd);
    }

    if (state.layers.roads) {
      const gRoads = svgEl("g", { id: "layer-roads" });
      (bm.road_segments || []).forEach(function (seg) {
        const isMain = seg.road_class === "motorway" || seg.road_class === "trunk";
        gRoads.appendChild(
          svgEl("path", {
            d: lineToPath(seg.geometry_lon_lat, proj),
            fill: "none",
            stroke: isMain ? "#f97316" : "#475569",
            "stroke-width": isMain ? "1.3" : "0.6",
            "stroke-opacity": isMain ? "0.65" : "0.4",
          })
        );
      });
      svg.appendChild(gRoads);
    }

    if (state.layers.places) {
      const gPlaces = svgEl("g", { id: "layer-places" });
      (bm.public_places || []).forEach(function (p) {
        const xy = proj.project(p.coordinate.longitude, p.coordinate.latitude);
        gPlaces.appendChild(
          svgEl("rect", {
            x: xy[0] - 2.5,
            y: xy[1] - 2.5,
            width: 5,
            height: 5,
            rx: 1,
            fill: "#e2e8f0",
            stroke: "#0284c7",
            "stroke-width": "1",
          })
        );
      });
      svg.appendChild(gPlaces);
    }

    if (!snap) {
      updateViewBox();
      return;
    }

    // Dashed observation relations inside corridor (NEVER an observed customer flight for network endpoints)
    if (state.layers.relations) {
      const gRel = svgEl("g", { id: "layer-relations" });
      (snap.map_relations || []).forEach(function (rel) {
        if (!rel.from_coordinate || !rel.to_coordinate) return;
        const p1 = proj.project(rel.from_coordinate.longitude, rel.from_coordinate.latitude);
        const p2 = proj.project(rel.to_coordinate.longitude, rel.to_coordinate.latitude);
        const isPhys = rel.relation_kind === "observed_physical_separation";
        const line = svgEl("line", {
          x1: p1[0],
          y1: p1[1],
          x2: p2[0],
          y2: p2[1],
          stroke: isPhys ? "#3b82f6" : "#d946ef",
          "stroke-width": "2.2",
          "stroke-dasharray": "6 4",
          "data-relation-kind": rel.relation_kind,
        });
        line.appendChild(svgEl("title", null, rel.note));
        gRel.appendChild(line);
      });
      svg.appendChild(gRel);
    }

    const intlItems = [];
    const gPhys = svgEl("g", { id: "layer-physical" });
    const gNet = svgEl("g", { id: "layer-network" });

    (snap.map_points || []).forEach(function (pt) {
      if (!pt.coordinate || pt.coordinate.latitude === null || pt.coordinate.longitude === null) {
        return; // Explicit zero-phantom-marker invariant
      }
      if (tblBody) {
        const tr = h("tr");
        tr.appendChild(h("td", null, pt.evidence_id));
        tr.appendChild(h("td", null, pt.event_type));
        tr.appendChild(h("td", null, pt.label));
        tr.appendChild(h("td", null, pt.coordinate.latitude.toFixed(3) + ", " + pt.coordinate.longitude.toFixed(3)));
        tr.appendChild(
          h(
            "td",
            null,
            (pt.confidence !== null ? "conf=" + pt.confidence : "conf=unknown") +
              (pt.precision_meters !== null ? " / ±" + Math.round(pt.precision_meters) + " m" : "")
          )
        );
        tr.appendChild(h("td", null, pt.physical_position_established ? "Yes" : "No (reference only)"));
        tblBody.appendChild(tr);
      }

      if (pt.international_inset || !pt.in_regional_corridor) {
        intlItems.push(pt);
        return;
      }

      const xy = proj.project(pt.coordinate.longitude, pt.coordinate.latitude);
      if (pt.event_type === "physical.estimate" && state.layers.physical) {
        if (pt.precision_meters !== null) {
          gPhys.appendChild(
            svgEl("circle", {
              cx: xy[0],
              cy: xy[1],
              r: proj.metersToPixels(pt.precision_meters).toFixed(1),
              fill: "rgba(59, 130, 246, 0.22)",
              stroke: "#60a5fa",
              "stroke-width": "1.3",
              "stroke-dasharray": "4 3",
              "data-evidence-id": pt.evidence_id,
            })
          );
        }
        const dot = svgEl("circle", {
          cx: xy[0],
          cy: xy[1],
          r: "6",
          fill: "#3b82f6",
          stroke: "#dbeafe",
          "stroke-width": "1.8",
          "data-evidence-id": pt.evidence_id,
        });
        dot.appendChild(svgEl("title", null, pt.evidence_id + " · " + pt.label + " (physical estimate)"));
        gPhys.appendChild(dot);
        gPhys.appendChild(
          svgEl("text", { x: xy[0] + 9, y: xy[1] - 6, fill: "#93c5fd", "font-size": "10", "font-weight": "700" }, pt.evidence_id)
        );
      } else if (pt.event_type === "network.endpoint" && state.layers.network) {
        const pts = [
          xy[0] + "," + (xy[1] - 8),
          xy[0] + 8 + "," + xy[1],
          xy[0] + "," + (xy[1] + 8),
          xy[0] - 8 + "," + xy[1],
        ].join(" ");
        const diamond = svgEl("polygon", {
          points: pts,
          fill: "#d946ef",
          stroke: "#fae8ff",
          "stroke-width": "1.6",
          "data-evidence-id": pt.evidence_id,
        });
        diamond.appendChild(svgEl("title", null, pt.evidence_id + " · " + pt.label + " (network ref only)"));
        gNet.appendChild(diamond);
        gNet.appendChild(
          svgEl("text", { x: xy[0] + 10, y: xy[1] + 4, fill: "#f0abfc", "font-size": "10", "font-weight": "700" }, pt.label + " (net)")
        );
      }
    });

    svg.appendChild(gPhys);
    svg.appendChild(gNet);

    if (inset) {
      clearEl(inset);
      if (!intlItems.length) {
        inset.textContent = "No out-of-corridor international network endpoints observed at this cutoff.";
      } else {
        intlItems.forEach(function (pt) {
          inset.appendChild(
            h(
              "div",
              null,
              pt.evidence_id +
                " · " +
                pt.label +
                " (" +
                pt.coordinate.latitude.toFixed(3) +
                ", " +
                pt.coordinate.longitude.toFixed(3) +
                ") · proxy_signal=" +
                pt.proxy_signal +
                " · physical_position=unknown"
            )
          );
        });
        (snap.map_relations || []).forEach(function (rel) {
          if (rel.relation_kind === "network_endpoint_relation") {
            inset.appendChild(
              h(
                "div",
                { class: "gft-net-rel-note" },
                "Dashed relation: " +
                  rel.from_label +
                  " ↔ " +
                  rel.to_label +
                  " (~" +
                  Math.round((rel.geodesic_distance_meters || 0) / 1000) +
                  " km reference separation — " +
                  rel.note +
                  ")"
              )
            );
          }
        });
      }
    }

    updateViewBox();
  }

  function renderSelectedEvent(snap) {
    const box = document.getElementById("gft-selected-event-box");
    if (!box) return;
    clearEl(box);
    if (!snap || !snap.timeline_items.length) {
      box.textContent = "No evidence visible at this cutoff.";
      return;
    }
    const item =
      snap.timeline_items.find(function (t) {
        return t.evidence_id === state.selectedEvidenceId;
      }) ||
      snap.timeline_items.find(function (t) {
        return t.is_transfer_event;
      }) ||
      snap.timeline_items[0];
    state.selectedEvidenceId = item.evidence_id;

    box.appendChild(h("div", { class: "gft-strong-accent" }, item.evidence_id + " · " + item.event_type));
    box.appendChild(h("div", null, item.summary));
    box.appendChild(h("div", null, "Source: " + item.source + " · Inference: " + item.inference_source));
    box.appendChild(h("div", null, "Occurred: " + item.occurred_at));
    box.appendChild(h("div", null, "Received: " + item.received_at + " · Available: " + item.available_at));
    if (item.is_late_arriving_receipt) {
      box.appendChild(
        h("div", { class: "gft-late-note" }, "Late-arriving verification receipt (delay " + item.availability_delay_seconds + " s).")
      );
    }
    if (item.is_transfer_event) {
      const ts = snap.case.transfer_summary;
      box.appendChild(
        h(
          "div",
          { class: "gft-transfer-box" },
          "Case transfer summary · Status: " +
            ts.status +
            " · Intent: " +
            (ts.intent_ref || "—") +
            " · Amount: " +
            formatAmount(ts.amount_minor, ts.currency) +
            " · Payee: " +
            (ts.beneficiary_ref || "—") +
            " · New payee: " +
            formatFinding(ts.new_beneficiary) +
            " · Binding consistent: " +
            formatFinding(ts.intent_binding_consistent) +
            " · Verification matched: " +
            formatFinding(ts.verification_matched)
        )
      );
    }
  }

  function renderSnapshot() {
    if (state.loggedOut) return;
    const snap = activeSnapshot();
    renderCaseQueue();
    renderMap(snap);

    const slider = document.getElementById("gft-time-slider");
    const cutoffEl = document.getElementById("gft-cutoff-display");
    const diffBox = document.getElementById("gft-diff-summary-box");
    const wmBody = document.getElementById("gft-watermarks-body");
    const permBox = document.getElementById("gft-permissions-box");
    const titleEl = document.getElementById("gft-case-title");
    const evList = document.getElementById("gft-event-list");
    const vpnBox = document.getElementById("gft-vpn-context-box");
    const ctrlList = document.getElementById("gft-controls-list");
    const gapList = document.getElementById("gft-gaps-list");
    const missGeoBox = document.getElementById("gft-missing-geo-box");
    const rbBox = document.getElementById("gft-runbook-box");
    const infBox = document.getElementById("gft-inference-sources-box");

    if (!snap) return;
    document.getElementById("gft-export-preview-wrap").hidden = true;
    document.getElementById("gft-export-preview").textContent = "";

    if (slider && state.replayBundle) {
      slider.max = String(Math.max(0, state.replayBundle.slider_steps.length - 1));
      slider.value = String(state.stepIndex);
    }
    if (cutoffEl) {
      cutoffEl.textContent = snap.snapshot_label + " · as_of=" + snap.as_of;
    }
    if (titleEl) {
      titleEl.textContent = "Case " + snap.case_id + " (" + snap.tenant_id + ")";
    }

    if (permBox) {
      clearEl(permBox);
      const p = snap.permissions;
      permBox.appendChild(h("div", null, "Verified role: " + p.role_scope));
      permBox.appendChild(h("div", null, "Tenant: " + p.tenant_id + " · Purpose: " + p.purpose));
      permBox.appendChild(h("div", null, "Read cases: yes · Export minimal: yes · Eval truth: denied · Actions: none"));
    }

    if (diffBox && state.replayBundle) {
      clearEl(diffBox);
      diffBox.textContent = "Comparison available at Snapshot 2.";
    }
    if (diffBox && state.replayBundle && snap.as_of === state.replayBundle.snapshot_2.as_of) {
      clearEl(diffBox);
      const d = state.replayBundle.diff;
      diffBox.appendChild(
        h(
          "div",
          null,
          "T05 Diff (" +
            d.snapshot_1_as_of +
            " → " +
            d.snapshot_2_as_of +
            "): Added evidence [" +
            (d.added_evidence_ids.join(", ") || "none") +
            "] · Late receipts [" +
            (d.late_arriving_receipt_ids.join(", ") || "none") +
            "]"
        )
      );
      d.control_transitions.forEach(function (ct) {
        diffBox.appendChild(
          h(
            "div",
            null,
            ct.control_id + ": " + ct.before_outcome + " → " + ct.after_outcome + (ct.changed ? " (updated)" : " (unchanged)")
          )
        );
      });
    }

    if (wmBody) {
      clearEl(wmBody);
      snap.case.source_watermarks.forEach(function (w) {
        const tr = h("tr");
        tr.appendChild(h("td", null, w.source + " (" + w.source_role + ")"));
        tr.appendChild(h("td", null, w.completeness_status));
        tr.appendChild(h("td", null, w.complete_through_at || "unknown"));
        tr.appendChild(h("td", null, w.confirmed_at || "—"));
        tr.appendChild(h("td", null, w.covers_cutoff ? "Yes" : "No (gap=" + (w.coverage_gap_seconds !== null ? w.coverage_gap_seconds + "s" : "unknown") + ")"));
        wmBody.appendChild(tr);
      });
    }

    renderSelectedEvent(snap);
    if (evList) {
      clearEl(evList);
      snap.timeline_items.forEach(function (item) {
        const isSel = item.evidence_id === state.selectedEvidenceId;
        const btn = h("button", {
          type: "button",
          class: "gft-btn",
          role: "option",
          "aria-selected": isSel ? "true" : "false",
          "data-evidence-id": item.evidence_id,
        });
        const top = h("div", null, item.evidence_id + " · " + item.event_type);
        if (item.is_transfer_event) {
          top.appendChild(h("span", { class: "gft-pill gft-pill-transfer" }, formatAmount(item.amount_minor, item.currency)));
        }
        if (item.is_late_arriving_receipt) top.appendChild(h("span", { class: "gft-pill gft-pill-late" }, "LATE RECEIPT"));
        btn.appendChild(top);
        btn.appendChild(
          h(
            "div",
            { class: "gft-meta-line" },
            item.occurred_at + " · avail " + item.available_at + " · " + item.source
          )
        );
        btn.addEventListener("click", function () {
          state.selectedEvidenceId = item.evidence_id;
          renderSnapshot();
        });
        evList.appendChild(btn);
      });
      // Keep the selection visible without moving the surrounding page on replay.
      const selected = evList.querySelector('[aria-selected="true"]');
      if (selected) {
        const bounds = evList.getBoundingClientRect();
        const row = selected.getBoundingClientRect();
        if (row.top < bounds.top) evList.scrollTop += row.top - bounds.top;
        else if (row.bottom > bounds.bottom) evList.scrollTop += row.bottom - bounds.bottom;
      }
    }

    if (vpnBox) {
      clearEl(vpnBox);
      vpnBox.appendChild(h("div", { class: "gft-strong" }, snap.vpn_context.summary));
      const ul = h("ul", { class: "gft-vpn-list" });
      snap.vpn_context.plausible_benign_reasons.forEach(function (r) {
        ul.appendChild(h("li", null, r));
      });
      vpnBox.appendChild(ul);
      vpnBox.appendChild(h("div", { class: "gft-meta-spaced" }, "Source: " + snap.vpn_context.inference_source));
    }

    if (ctrlList) {
      clearEl(ctrlList);
      snap.controls.forEach(function (c) {
        const cls = c.is_verified ? "gft-status-box gft-status-pass" : "gft-status-box gft-status-missing";
        const card = h("div", { class: cls });
        card.appendChild(h("div", { class: "gft-strong" }, c.control_id + " (" + c.policy_revision + " " + c.clause_locator + "): " + c.outcome));
        card.appendChild(h("div", null, c.gap_summary));
        card.appendChild(h("div", { class: "gft-meta-line" }, "Evidence: [" + (c.evidence_ids.join(", ") || "none") + "] · Owner: " + c.owner_role));
        ctrlList.appendChild(card);
      });
    }

    if (gapList) {
      clearEl(gapList);
      snap.unresolved_gaps.forEach(function (g) {
        const card = h("div", { class: "gft-status-box gft-status-missing" });
        card.appendChild(h("div", { class: "gft-strong" }, "Gap: " + g.gap_code + " (owner: " + g.owner_role + ")"));
        card.appendChild(h("div", null, g.description));
        gapList.appendChild(card);
      });
    }

    if (missGeoBox) {
      clearEl(missGeoBox);
      if (!snap.missing_geo_evidence.length) {
        missGeoBox.textContent = "No missing geographic evidence at this cutoff.";
      } else {
        snap.missing_geo_evidence.forEach(function (m) {
          missGeoBox.appendChild(h("div", null, m.evidence_id + " (" + m.source + "): " + m.reason));
        });
      }
    }

    if (rbBox) {
      clearEl(rbBox);
      rbBox.appendChild(h("div", { class: "gft-strong" }, "Runbook: " + snap.runbook_revision + " · Action status: " + snap.case.action_status));
      snap.next_steps.forEach(function (ns) {
        rbBox.appendChild(h("div", null, "• " + ns.step + " (owner: " + ns.owner_role + ", human auth required)"));
      });
    }

    if (infBox) {
      clearEl(infBox);
      snap.inference_sources.forEach(function (inf) {
        const card = h("div", { class: "gft-status-box" });
        card.appendChild(h("div", { class: "gft-strong" }, inf.source_kind + " · " + inf.engine_or_dataset_version));
        card.appendChild(h("div", null, inf.basis + " (ML/LLM: false)"));
        infBox.appendChild(card);
      });
    }
  }

  function stopPlayback() {
    if (state.playTimer !== null) {
      window.clearInterval(state.playTimer);
      state.playTimer = null;
    }
    const playBtn = document.getElementById("btn-replay-play");
    if (playBtn) playBtn.setAttribute("aria-pressed", "false");
  }

  function clearViewStateOnLogout() {
    stopPlayback();
    state.loggedOut = true;
    state.baseMap = null;
    state.stepIndex = 0;
    const slider = document.getElementById("gft-time-slider");
    if (slider) {
      slider.value = "0";
      slider.max = "0";
    }
    const embedded = document.getElementById("gft-embedded-dashboard");
    if (embedded) embedded.remove();
    document.querySelectorAll("button, input, select").forEach(function (control) {
      control.disabled = true;
    });
    state.caseQueue = [];
    state.replayBundle = null;
    state.readerSnapshot = null;
    state.minimalExport = null;
    state.selectedEvidenceId = null;
    [
      "gft-map-meta",
      "gft-case-title",
      "gft-cutoff-display",
      "gft-diff-summary-box",
      "gft-international-inset",
      "gft-vpn-context-box",
      "gft-missing-geo-box",
      "gft-runbook-box",
      "gft-case-list",
      "gft-event-list",
      "gft-controls-list",
      "gft-gaps-list",
      "gft-watermarks-body",
      "gft-map-table-body",
      "gft-inference-sources-box",
    ].forEach(function (id) {
      clearEl(document.getElementById(id));
    });
    const svg = document.getElementById("gft-map-svg");
    if (svg) clearEl(svg);
    const permBox = document.getElementById("gft-permissions-box");
    if (permBox) permBox.textContent = "Session ended. View state cleared and invalidated.";
    const expWrap = document.getElementById("gft-export-preview-wrap");
    if (expWrap) expWrap.hidden = true;
    const expPre = document.getElementById("gft-export-preview");
    if (expPre) expPre.textContent = "";
    const selBox = document.getElementById("gft-selected-event-box");
    if (selBox) selBox.textContent = "View state cleared on logout.";
    document.body.setAttribute("data-gft-logged-out", "true");
  }

  function offlineExport(snap) {
    const receipt = state.minimalExport;
    return receipt && receipt.as_of === snap.as_of ? receipt : {
      mode: "synthetic",
      case_id: snap.case_id,
      trace_id: snap.trace_id,
      tenant_id: snap.tenant_id,
      as_of: snap.as_of,
      evidence_ids: snap.timeline_items.map(function (t) {
        return t.evidence_id;
      }),
      transfer_summary: snap.case.transfer_summary,
      controls: snap.controls,
      unresolved_gaps: snap.unresolved_gaps,
      vpn_uncertainty_summary: snap.vpn_context.summary,
      action_status: "none",
      state_sha256: snap.state_sha256,
    };
  }

  function casePath(item, operation) {
    return "cases/" + encodeURIComponent(item.case_id) + "/" + operation + "?as_of=" + encodeURIComponent(item.as_of);
  }

  function matchesCutoff(payload, item) {
    const expected = cutoffKey(item.as_of);
    return expected !== null && payload.case_id === item.case_id &&
      typeof item.trace_id === "string" && payload.trace_id === item.trace_id &&
      cutoffKey(payload.as_of) === expected;
  }

  async function triggerMinimalExport() {
    const snap = activeSnapshot();
    if (!snap || state.loggedOut) return;
    const requestId = state.requestId;
    let payload;
    try {
      payload = state.replayBundle ? offlineExport(snap) : await getLocalJson(casePath(snap, "export"));
      if (state.loggedOut || requestId !== state.requestId || snap !== activeSnapshot()) return;
      if (!matchesCutoff(payload, snap) || payload.tenant_id !== snap.tenant_id) {
        throw new Error("Export scope mismatch");
      }
    } catch {
      if (!state.loggedOut && requestId === state.requestId) {
        clearViewStateOnLogout();
        document.getElementById("gft-permissions-box").textContent = "Export unavailable. View cleared. Reload to retry.";
      }
      return;
    }
    const text = JSON.stringify(payload, null, 2);
    const wrap = document.getElementById("gft-export-preview-wrap");
    const pre = document.getElementById("gft-export-preview");
    if (wrap && pre) {
      wrap.hidden = false;
      pre.textContent = text;
    }
  }

  function wireControls() {
    const slider = document.getElementById("gft-time-slider");
    if (slider) {
      slider.addEventListener("input", function () {
        stopPlayback();
        state.stepIndex = Number(slider.value);
        renderSnapshot();
      });
    }
    const playBtn = document.getElementById("btn-replay-play");
    if (playBtn) {
      playBtn.addEventListener("click", function () {
        if (!state.replayBundle || state.loggedOut) return;
        stopPlayback();
        playBtn.setAttribute("aria-pressed", "true");
        state.playTimer = window.setInterval(function () {
          const maxIdx = state.replayBundle.slider_steps.length - 1;
          if (state.stepIndex >= maxIdx) {
            stopPlayback();
            return;
          }
          state.stepIndex += 1;
          renderSnapshot();
        }, 1200);
      });
    }
    const pauseBtn = document.getElementById("btn-replay-pause");
    if (pauseBtn) pauseBtn.addEventListener("click", stopPlayback);

    const prevBtn = document.getElementById("btn-replay-prev");
    if (prevBtn) {
      prevBtn.addEventListener("click", function () {
        stopPlayback();
        state.stepIndex = Math.max(0, state.stepIndex - 1);
        renderSnapshot();
      });
    }
    const nextBtn = document.getElementById("btn-replay-next");
    if (nextBtn) {
      nextBtn.addEventListener("click", function () {
        if (!state.replayBundle) return;
        stopPlayback();
        state.stepIndex = Math.min(state.replayBundle.slider_steps.length - 1, state.stepIndex + 1);
        renderSnapshot();
      });
    }
    const s1Btn = document.getElementById("btn-snap-1");
    if (s1Btn) {
      s1Btn.addEventListener("click", function () {
        if (!state.replayBundle) return;
        stopPlayback();
        const idx = state.replayBundle.slider_steps.findIndex(function (s) {
          return s.as_of === state.replayBundle.snapshot_1.as_of;
        });
        state.stepIndex = idx >= 0 ? idx : 0;
        renderSnapshot();
      });
    }
    const s2Btn = document.getElementById("btn-snap-2");
    if (s2Btn) {
      s2Btn.addEventListener("click", function () {
        if (!state.replayBundle) return;
        stopPlayback();
        const idx = state.replayBundle.slider_steps.findIndex(function (s) {
          return s.as_of === state.replayBundle.snapshot_2.as_of;
        });
        state.stepIndex = idx >= 0 ? idx : state.replayBundle.slider_steps.length - 1;
        renderSnapshot();
      });
    }

    const tblBtn = document.getElementById("btn-toggle-table");
    const tblWrap = document.getElementById("gft-map-table-wrap");
    if (tblBtn && tblWrap) {
      tblBtn.addEventListener("click", function () {
        const nextHidden = !tblWrap.hidden;
        tblWrap.hidden = nextHidden;
        tblBtn.setAttribute("aria-pressed", nextHidden ? "false" : "true");
      });
    }

    const zIn = document.getElementById("btn-zoom-in");
    const zOut = document.getElementById("btn-zoom-out");
    const zReset = document.getElementById("btn-zoom-reset");
    if (zIn) zIn.addEventListener("click", function () { state.zoom = Math.min(4.0, state.zoom * 1.25); updateViewBox(); });
    if (zOut) zOut.addEventListener("click", function () { state.zoom = Math.max(1.0, state.zoom / 1.25); updateViewBox(); });
    if (zReset) zReset.addEventListener("click", function () { state.zoom = 1.0; updateViewBox(); });

    const sortSel = document.getElementById("gft-case-sort");
    if (sortSel) sortSel.addEventListener("change", renderCaseQueue);

    [
      ["toggle-boundaries", "boundaries"],
      ["toggle-roads", "roads"],
      ["toggle-places", "places"],
      ["toggle-physical", "physical"],
      ["toggle-network", "network"],
      ["toggle-relations", "relations"],
    ].forEach(function (pair) {
      const el = document.getElementById(pair[0]);
      if (el) {
        el.addEventListener("change", function () {
          state.layers[pair[1]] = Boolean(el.checked);
          renderMap(activeSnapshot());
        });
      }
    });

    const exportBtn = document.getElementById("btn-export-case");
    if (exportBtn) exportBtn.addEventListener("click", triggerMinimalExport);

    const logoutBtn = document.getElementById("btn-logout-clear");
    if (logoutBtn) logoutBtn.addEventListener("click", clearViewStateOnLogout);
  }

  function setCaseStatus(scope, message) {
    document.getElementById("gft-permissions-box").textContent = scope;
    document.getElementById("gft-case-title").textContent = "Case Inspector";
    document.getElementById("gft-selected-event-box").textContent = message;
    document.getElementById("gft-cutoff-display").textContent = "No case selected";
    document.getElementById("gft-diff-summary-box").textContent = "Open a two-cutoff replay to compare snapshots.";
    ["gft-vpn-context-box", "gft-missing-geo-box", "gft-runbook-box"].forEach(function (id) {
      document.getElementById(id).textContent = "No case evidence loaded.";
    });
  }

  async function getLocalJson(path) {
    const controller = new AbortController();
    const timeout = setTimeout(function () { controller.abort(); }, 15000);
    try {
      const res = await fetch("/v1/dashboard/" + path, {
        credentials: "same-origin", cache: "no-store", redirect: "error", signal: controller.signal,
      });
      if (!res.ok) throw new Error(String(res.status));
      return await res.json();
    } finally {
      clearTimeout(timeout);
    }
  }

  function showReaderError(error) {
    if (state.loggedOut) return;
    state.caseQueue = [];
    state.readerSnapshot = null;
    const message = {
      "401": "Reader access required. Open this view through the authorized reader service.",
      "403": "Access denied. This view requires the reader role.",
      "404": "Case unavailable for this reader.",
    }[error.message] || "Case service unavailable. Retry by reloading this page.";
    setCaseStatus(message, "No case evidence loaded.");
    document.getElementById("gft-case-list").textContent = "Case queue unavailable.";
    document.getElementById("gft-case-sort").disabled = true;
  }

  async function openReaderCase(item) {
    if (state.loggedOut || state.replayBundle) return;
    const path = casePath(item, "snapshot");
    const requestId = ++state.requestId;
    try {
      const snap = await getLocalJson(path);
      if (state.loggedOut || requestId !== state.requestId) return;
      if (!matchesCutoff(snap, item)) {
        throw new Error("Snapshot mismatch");
      }
      state.readerSnapshot = snap;
      document.getElementById("btn-export-case").disabled = false;
      state.selectedEvidenceId = null;
      renderSnapshot();
      document.getElementById("gft-diff-summary-box").textContent = "Single snapshot at the queue cutoff.";
    } catch (error) {
      if (state.loggedOut || requestId !== state.requestId) return;
      clearViewStateOnLogout();
      document.getElementById("gft-permissions-box").textContent = "Case access unavailable. View cleared. Reload to retry.";
    }
  }

  async function loadReaderQueue() {
    try {
      const result = await getLocalJson("cases");
      if (state.loggedOut) return;
      if (!Array.isArray(result.cases) || !result.cases.every(function (item) {
        return item && typeof item.case_id === "string" && typeof item.trace_id === "string" &&
          cutoffKey(item.as_of) !== null;
      })) throw new Error("Invalid queue");
      state.caseQueue = result.cases;
      document.getElementById("gft-case-sort").disabled = result.cases.length < 2;
      setCaseStatus("Reader access verified. Read-only case queue.", "Choose a case from the queue.");
      renderCaseQueue();
    } catch (error) {
      showReaderError(error);
    }
  }

  async function loadReferenceMap() {
    try {
      const map = await getLocalJson("map-base");
      if (state.loggedOut) return;
      if (!map || !map.coverage_bbox) throw new Error("Missing map context");
      state.baseMap = map;
      renderMap(activeSnapshot());
    } catch {
      if (state.loggedOut) return;
      state.baseMap = null;
      clearEl(document.getElementById("gft-map-svg"));
      document.getElementById("gft-map-meta").textContent = "Local map unavailable.";
      document.getElementById("gft-attribution-bar").textContent = "No geographic layers loaded.";
      document.querySelectorAll(".gft-layer-toggles input, .gft-map-toolbar button").forEach(function (control) {
        control.disabled = true;
      });
    }
  }

  function bootstrap() {
    wireControls();
    const embedded = document.getElementById("gft-embedded-dashboard");
    if (embedded && embedded.textContent) {
      const payload = JSON.parse(embedded.textContent);
      state.baseMap = payload.base_map;
      state.caseQueue = payload.case_queue || [];
      state.replayBundle = payload.replay_bundle || null;
      state.minimalExport = payload.minimal_export || null;
      if (state.replayBundle) {
        const idx = state.replayBundle.slider_steps.findIndex(function (s) {
          return s.as_of === state.replayBundle.snapshot_1.as_of;
        });
        state.stepIndex = idx >= 0 ? idx : 0;
      }
      renderSnapshot();
      document.body.setAttribute("data-gft-dashboard-ready", "true");
      return;
    }

    // The HTTP shell never manufactures or stores a reader credential.
    document.querySelectorAll(".gft-replay-controls button, #gft-time-slider, #btn-export-case").forEach(function (control) {
      control.disabled = true;
    });
    Promise.all([loadReaderQueue(), loadReferenceMap()]).then(function () {
      if (!state.loggedOut) document.body.setAttribute("data-gft-dashboard-ready", "true");
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootstrap);
  } else {
    bootstrap();
  }
})();
