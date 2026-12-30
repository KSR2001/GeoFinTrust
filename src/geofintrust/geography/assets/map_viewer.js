/* GeoFinTrust Phase 05 Offline Geographical Viewer Script
 * Strict offline execution: loads data strictly from same-origin /v1/geography/viewer/data
 * or embedded JSON script tag; makes zero external requests and plots zero phantom markers.
 */
(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const state = {
    scene: null,
    activeScenarioId: "muenster_dortmund_route",
    zoom: 1.0,
    panX: 0,
    panY: 0,
    cspViolations: 0,
    layers: {
      boundaries: true,
      roads: true,
      places: true,
      route: true,
      observations: true,
      networkRefs: true,
    },
  };

  document.addEventListener("securitypolicyviolation", function () {
    state.cspViolations += 1;
    const el = document.getElementById("gft-offline-status");
    if (el) {
      el.textContent = "CSP Violation Count: " + state.cspViolations;
    }
  });

  function svgEl(tag, attrs, textContent) {
    const el = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (key) {
        el.setAttribute(key, String(attrs[key]));
      });
    }
    if (textContent !== undefined && textContent !== null) {
      el.textContent = String(textContent);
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
    if (!coords || coords.length < 2) {
      return "";
    }
    return coords
      .map(function (pt, idx) {
        const xy = proj.project(pt[0], pt[1]);
        return (idx === 0 ? "M" : "L") + xy[0] + " " + xy[1];
      })
      .join(" ");
  }

  function updateViewBox() {
    const svg = document.getElementById("gft-map-svg");
    if (!svg) return;
    const baseW = 900;
    const baseH = 680;
    const w = baseW / state.zoom;
    const h = baseH / state.zoom;
    const x = (baseW - w) / 2.0 + state.panX;
    const y = (baseH - h) / 2.0 + state.panY;
    svg.setAttribute("viewBox", [x.toFixed(1), y.toFixed(1), w.toFixed(1), h.toFixed(1)].join(" "));
  }

  function renderMap() {
    const scene = state.scene;
    if (!scene) return;
    const svg = document.getElementById("gft-map-svg");
    while (svg.firstChild) {
      svg.removeChild(svg.firstChild);
    }

    const proj = makeProjector(scene.coverage_bbox, 900, 680, 28);
    const scenario =
      scene.scenarios.find(function (s) {
        return s.scenario_id === state.activeScenarioId;
      }) || scene.scenarios[0];

    // 1. Administrative boundaries layer (Geobasis NRW DVG2)
    if (state.layers.boundaries) {
      const gBnd = svgEl("g", { id: "layer-boundaries", "data-layer": "boundaries" });
      scene.boundaries.forEach(function (b) {
        const isCore = b.region_role === "core_city";
        const path = svgEl("path", {
          d: ringsToPath(b.multipolygon_coordinates, proj),
          fill: isCore ? "rgba(56, 189, 248, 0.16)" : "rgba(148, 163, 184, 0.08)",
          stroke: isCore ? "#38bdf8" : "#64748b",
          "stroke-width": isCore ? "1.8" : "0.9",
          "data-boundary-code": b.boundary_code,
          "data-boundary-name": b.name,
        });
        path.appendChild(svgEl("title", null, b.name + " (" + b.boundary_code + ", " + b.area_sq_km + " km²)"));
        gBnd.appendChild(path);

        const cxy = proj.project(b.centroid.longitude, b.centroid.latitude);
        gBnd.appendChild(
          svgEl(
            "text",
            {
              x: cxy[0],
              y: cxy[1],
              fill: isCore ? "#e0f2fe" : "#94a3b8",
              "font-size": isCore ? "13" : "9",
              "font-weight": isCore ? "700" : "500",
              "text-anchor": "middle",
            },
            b.name
          )
        );
      });
      svg.appendChild(gBnd);
    }

    // 2. Bounded regional road network layer (OpenStreetMap ODbL 1.0)
    if (state.layers.roads) {
      const gRoads = svgEl("g", { id: "layer-roads", "data-layer": "roads" });
      const classStyles = {
        motorway: { stroke: "#f97316", width: "1.5", opacity: "0.75" },
        motorway_link: { stroke: "#f97316", width: "0.9", opacity: "0.55" },
        trunk: { stroke: "#fb923c", width: "1.3", opacity: "0.7" },
        trunk_link: { stroke: "#fb923c", width: "0.8", opacity: "0.5" },
        primary: { stroke: "#eab308", width: "1.1", opacity: "0.65" },
        primary_link: { stroke: "#eab308", width: "0.7", opacity: "0.45" },
        secondary: { stroke: "#64748b", width: "0.8", opacity: "0.5" },
        secondary_link: { stroke: "#64748b", width: "0.6", opacity: "0.4" },
        tertiary: { stroke: "#475569", width: "0.6", opacity: "0.4" },
        tertiary_link: { stroke: "#475569", width: "0.5", opacity: "0.35" },
      };
      scene.road_segments.forEach(function (seg) {
        const st = classStyles[seg.road_class] || { stroke: "#475569", width: "0.6", opacity: "0.4" };
        gRoads.appendChild(
          svgEl("path", {
            d: lineToPath(seg.geometry_lon_lat, proj),
            fill: "none",
            stroke: st.stroke,
            "stroke-width": st.width,
            "stroke-opacity": st.opacity,
          })
        );
      });
      svg.appendChild(gRoads);
    }

    // 3. Calculated road route layer (ONLY rendered when status === "connected")
    if (state.layers.route && scenario && scenario.route && scenario.route.status === "connected") {
      const gRoute = svgEl("g", { id: "layer-route", "data-layer": "route" });
      const routePath = svgEl("path", {
        d: lineToPath(scenario.route.route_geometry_lon_lat, proj),
        fill: "none",
        stroke: "#22c55e",
        "stroke-width": "3.6",
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        "data-route-status": "connected",
      });
      routePath.appendChild(
        svgEl(
          "title",
          null,
          "Road route (" +
            scenario.route.routing_profile +
            "): " +
            (scenario.route.road_distance_meters / 1000).toFixed(2) +
            " km"
        )
      );
      gRoute.appendChild(routePath);
      svg.appendChild(gRoute);
    }

    // 4. Public places layer
    if (state.layers.places) {
      const gPlaces = svgEl("g", { id: "layer-places", "data-layer": "places" });
      scene.public_places.forEach(function (p) {
        const xy = proj.project(p.coordinate.longitude, p.coordinate.latitude);
        const isMajor =
          p.category === "airport" ||
          p.category === "university" ||
          p.name.indexOf("Hauptbahnhof") !== -1 ||
          p.name === "Dortmund Hbf" ||
          p.name === "Historisches Rathaus" ||
          p.name === "Friedensplatz";
        const marker = svgEl("rect", {
          x: xy[0] - (isMajor ? 4 : 2.5),
          y: xy[1] - (isMajor ? 4 : 2.5),
          width: isMajor ? 8 : 5,
          height: isMajor ? 8 : 5,
          rx: 1.5,
          fill: isMajor ? "#f8fafc" : "#cbd5e1",
          stroke: "#0284c7",
          "stroke-width": isMajor ? "1.6" : "1.0",
          "data-place-id": p.place_id,
          "data-place-category": p.category,
        });
        marker.appendChild(
          svgEl("title", null, p.name + " [" + p.category + ", " + p.municipality + "]")
        );
        gPlaces.appendChild(marker);
        if (isMajor) {
          gPlaces.appendChild(
            svgEl(
              "text",
              {
                x: xy[0] + 7,
                y: xy[1] + 3,
                fill: "#e2e8f0",
                "font-size": "9.5",
                "font-weight": "600",
              },
              p.name
            )
          );
        }
      });
      svg.appendChild(gPlaces);
    }

    // 5. Physical observations & uncertainty circles (NEVER plots missing coordinates!)
    if (state.layers.observations && scenario) {
      const gObs = svgEl("g", { id: "layer-observations", "data-layer": "observations" });
      (scenario.physical_observations || []).forEach(function (obs) {
        if (!obs.coordinate || obs.coordinate.latitude === null || obs.coordinate.longitude === null) {
          // Explicit safety invariant: missing coordinates are NEVER rendered as markers
          return;
        }
        const xy = proj.project(obs.coordinate.longitude, obs.coordinate.latitude);
        if (obs.precision_meters !== null && obs.precision_meters !== undefined) {
          const rPx = proj.metersToPixels(obs.precision_meters);
          const uncCircle = svgEl("circle", {
            cx: xy[0],
            cy: xy[1],
            r: rPx.toFixed(1),
            fill: "rgba(59, 130, 246, 0.22)",
            stroke: "#60a5fa",
            "stroke-width": "1.3",
            "stroke-dasharray": "4 3",
            "data-observation-kind": "physical_uncertainty",
            "data-event-id": obs.event_id,
          });
          uncCircle.appendChild(
            svgEl(
              "title",
              null,
              obs.event_id + " physical uncertainty radius: " + obs.precision_meters + " m (confidence=" + obs.confidence + ")"
            )
          );
          gObs.appendChild(uncCircle);
        }
        const dot = svgEl("circle", {
          cx: xy[0],
          cy: xy[1],
          r: "5.5",
          fill: "#3b82f6",
          stroke: "#dbeafe",
          "stroke-width": "1.8",
          "data-observation-kind": "physical_estimate",
          "data-event-id": obs.event_id,
        });
        dot.appendChild(svgEl("title", null, obs.label + " (" + obs.event_id + ")"));
        gObs.appendChild(dot);
        gObs.appendChild(
          svgEl(
            "text",
            {
              x: xy[0] + 9,
              y: xy[1] - 6,
              fill: "#93c5fd",
              "font-size": "10",
              "font-weight": "700",
            },
            obs.event_id + " (physical)"
          )
        );
      });
      svg.appendChild(gObs);
    }

    // 6. Regional network reference diamonds (distinct symbol from physical circles)
    if (state.layers.networkRefs && scenario) {
      const gNet = svgEl("g", { id: "layer-network-refs", "data-layer": "network_references" });
      (scenario.regional_network_markers || []).forEach(function (net) {
        if (!net.coordinate) return;
        const xy = proj.project(net.coordinate.longitude, net.coordinate.latitude);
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
          "data-observation-kind": "network_endpoint_reference",
          "data-endpoint-label": net.label,
        });
        diamond.appendChild(
          svgEl("title", null, "Network endpoint reference only (NOT physical position): " + net.label)
        );
        gNet.appendChild(diamond);
        gNet.appendChild(
          svgEl(
            "text",
            {
              x: xy[0] + 11,
              y: xy[1] + 4,
              fill: "#f0abfc",
              "font-size": "10.5",
              "font-weight": "700",
            },
            net.label + " (network ref)"
          )
        );
      });
      svg.appendChild(gNet);
    }

    updateViewBox();
    renderInspector(scenario);
  }

  function renderInspector(scenario) {
    const titleEl = document.getElementById("gft-scenario-title");
    const descEl = document.getElementById("gft-scenario-desc");
    const routeBox = document.getElementById("gft-route-status-box");
    const missingBox = document.getElementById("gft-missing-locations-box");
    const netInset = document.getElementById("gft-network-inset-box");

    if (!scenario) return;
    titleEl.textContent = scenario.title;
    descEl.textContent = scenario.description;

    // Route panel
    routeBox.className = "gft-status-box";
    if (!scenario.route) {
      routeBox.textContent = "No road route requested for this scenario.";
    } else if (scenario.route.status === "connected") {
      routeBox.classList.add("gft-status-connected");
      routeBox.innerHTML =
        "<strong>Route status:</strong> <code>connected</code><br>" +
        "<strong>Road distance:</strong> " +
        (scenario.route.road_distance_meters / 1000).toFixed(2) +
        " km (" +
        scenario.route.road_distance_meters.toFixed(1) +
        " m)<br>" +
        "<strong>Estimated duration:</strong> " +
        (scenario.route.estimated_duration_seconds / 60).toFixed(1) +
        " min (static profile)<br>" +
        "<strong>Edges / Visited:</strong> " +
        scenario.route.path_edge_ids.length +
        " edges / " +
        scenario.route.visited_node_count +
        " nodes";
    } else {
      routeBox.classList.add("gft-status-broken");
      let snapHtml = "";
      if (
        scenario.route.origin_snap_distance_meters !== null &&
        scenario.route.origin_snap_distance_meters !== undefined &&
        scenario.route.destination_snap_distance_meters !== null &&
        scenario.route.destination_snap_distance_meters !== undefined
      ) {
        snapHtml =
          "<br><strong>Access snaps (origin / destination):</strong> " +
          scenario.route.origin_snap_distance_meters.toFixed(1) +
          " m / " +
          scenario.route.destination_snap_distance_meters.toFixed(1) +
          " m";
        if (scenario.route.origin_node_id) {
          snapHtml += " (node <code>" + escapeHtml(scenario.route.origin_node_id) + "</code>)";
        }
      }
      let fallbackHtml = "";
      if (scenario.route.geodesic_fallback_reference) {
        const distM = scenario.route.geodesic_fallback_reference.distance_meters;
        const formatted =
          distM < 1000
            ? distM.toFixed(1) + " m (" + (distM / 1000).toFixed(3) + " km)"
            : (distM / 1000).toFixed(2) + " km";
        fallbackHtml =
          "<br><strong>Separate geodesic reference (NOT a road route):</strong> " + formatted;
      }
      const distNote =
        scenario.route.status === "same_snapped_node"
          ? "unavailable (insufficient arterial graph resolution; never 0 m / 0 s)"
          : "unavailable (never substituted)";
      routeBox.innerHTML =
        "<strong>Route status:</strong> <code>" +
        escapeHtml(scenario.route.status) +
        "</code><br>" +
        "<strong>Road distance / duration:</strong> " +
        distNote +
        snapHtml +
        "<br><strong>Reason:</strong> " +
        escapeHtml(scenario.route.failure_reason || "Route unavailable") +
        fallbackHtml;
    }

    // Missing / unavailable locations panel (strictly zero phantom markers)
    const missingItems = scenario.missing_locations || [];
    if (missingItems.length === 0) {
      missingBox.className = "gft-status-box";
      missingBox.textContent = "No missing coordinates in this scenario.";
    } else {
      missingBox.className = "gft-status-box gft-status-missing";
      missingBox.innerHTML =
        "<strong>Explicit missing / unavailable locations (" +
        missingItems.length +
        ") — zero map markers plotted:</strong><ul>" +
        missingItems
          .map(function (m) {
            return (
              "<li><code>" +
              escapeHtml(m.event_id) +
              "</code>: " +
              escapeHtml(m.reason) +
              "</li>"
            );
          })
          .join("") +
        "</ul>";
    }

    // Separate international network endpoint reference callout
    const netNotes = scenario.international_network_links || [];
    if (netNotes.length === 0) {
      netInset.textContent =
        "No cross-border network reference active in this scenario. International endpoints remain separate reference data.";
    } else {
      netInset.innerHTML =
        "<strong>Separate International Network Reference (ADR-13):</strong><ul>" +
        netNotes
          .map(function (lnk) {
            return (
              "<li><strong>" +
              escapeHtml(lnk.origin_label) +
              " ↔ " +
              escapeHtml(lnk.destination_label) +
              "</strong>: " +
              (lnk.geodesic_distance_meters / 1000).toFixed(2) +
              " km geodesic separation · <code>establishes_physical_travel=false</code> · " +
              escapeHtml(lnk.note) +
              "</li>"
            );
          })
          .join("") +
        "</ul>";
    }
  }

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function initControls(scene) {
    // Scenario buttons
    const list = document.getElementById("gft-scenario-list");
    list.innerHTML = "";
    scene.scenarios.forEach(function (sc) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "gft-btn";
      btn.dataset.scenarioId = sc.scenario_id;
      btn.setAttribute("aria-pressed", sc.scenario_id === state.activeScenarioId ? "true" : "false");
      btn.textContent = sc.short_label;
      btn.addEventListener("click", function () {
        state.activeScenarioId = sc.scenario_id;
        Array.prototype.forEach.call(list.querySelectorAll("button"), function (b) {
          b.setAttribute("aria-pressed", b.dataset.scenarioId === sc.scenario_id ? "true" : "false");
        });
        renderMap();
      });
      list.appendChild(btn);
    });

    // Layer checkboxes
    [
      ["toggle-boundaries", "boundaries"],
      ["toggle-roads", "roads"],
      ["toggle-places", "places"],
      ["toggle-route", "route"],
      ["toggle-observations", "observations"],
      ["toggle-network-refs", "networkRefs"],
    ].forEach(function (pair) {
      const input = document.getElementById(pair[0]);
      if (!input) return;
      input.checked = state.layers[pair[1]];
      input.addEventListener("change", function () {
        state.layers[pair[1]] = Boolean(input.checked);
        renderMap();
      });
    });

    // Zoom controls
    document.getElementById("btn-zoom-in").addEventListener("click", function () {
      state.zoom = Math.min(8.0, Number((state.zoom * 1.35).toFixed(2)));
      updateViewBox();
    });
    document.getElementById("btn-zoom-out").addEventListener("click", function () {
      state.zoom = Math.max(1.0, Number((state.zoom / 1.35).toFixed(2)));
      if (state.zoom === 1.0) {
        state.panX = 0;
        state.panY = 0;
      }
      updateViewBox();
    });
    document.getElementById("btn-zoom-reset").addEventListener("click", function () {
      state.zoom = 1.0;
      state.panX = 0;
      state.panY = 0;
      updateViewBox();
    });

    // Attribution & metadata
    document.getElementById("gft-attribution-bar").textContent =
      "Attribution: " + scene.attributions.join(" | ");
    document.getElementById("gft-dataset-meta").textContent =
      "Dataset: " +
      scene.dataset_version_id +
      " · CRS: " +
      scene.crs +
      " · Boundaries: " +
      scene.boundaries.length +
      " · Places: " +
      scene.public_places.length +
      " · Road edges: " +
      scene.total_road_edges +
      " · Network hubs: " +
      scene.network_endpoints.length;

    // International network endpoints table
    const tbody = document.getElementById("gft-network-table-body");
    tbody.innerHTML = scene.network_endpoints
      .map(function (ep) {
        return (
          "<tr><td>" +
          escapeHtml(ep.label) +
          " (" +
          escapeHtml(ep.country_code) +
          ")</td><td>" +
          ep.coordinate.latitude.toFixed(4) +
          ", " +
          ep.coordinate.longitude.toFixed(4) +
          "</td><td>±" +
          (ep.representative_uncertainty_meters / 1000).toFixed(0) +
          " km</td></tr>"
        );
      })
      .join("");
  }

  function boot() {
    const embedded = document.getElementById("gft-embedded-scene");
    if (embedded && embedded.textContent && embedded.textContent.trim()) {
      state.scene = JSON.parse(embedded.textContent);
      initControls(state.scene);
      renderMap();
      document.body.dataset.gftMapReady = "true";
      return;
    }

    fetch("/v1/geography/viewer/data", { credentials: "same-origin" })
      .then(function (resp) {
        if (!resp.ok) {
          throw new Error("Local viewer data request failed: HTTP " + resp.status);
        }
        return resp.json();
      })
      .then(function (scene) {
        state.scene = scene;
        initControls(scene);
        renderMap();
        document.body.dataset.gftMapReady = "true";
      })
      .catch(function (err) {
        const box = document.getElementById("gft-route-status-box");
        if (box) {
          box.className = "gft-status-box gft-status-broken";
          box.textContent = "Offline scene load error: " + String(err);
        }
      });
  }

  window.__GFT_PHASE05_VIEWER__ = {
    getState: function () {
      return {
        ready: document.body.dataset.gftMapReady === "true",
        activeScenarioId: state.activeScenarioId,
        cspViolations: state.cspViolations,
        datasetVersionId: state.scene ? state.scene.dataset_version_id : null,
      };
    },
    selectScenario: function (scenarioId) {
      const btn = document.querySelector('button[data-scenario-id="' + scenarioId + '"]');
      if (btn) btn.click();
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
