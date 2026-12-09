/* Catalyst Radar — the dashboard's script.
 *
 * No framework, no build step. It reads four JSON files the pipeline writes
 * and renders them.
 *
 * Everything is built with DOM nodes rather than innerHTML: the headlines
 * are other people's text, and they end up on a public page.
 */

(function () {
  "use strict";

  var DATA = "data/";

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function num(value) {
    return (value === null || value === undefined || isNaN(value))
      ? "—"
      : Number(value).toLocaleString("en-US");
  }

  function pct(value, digits) {
    if (value === null || value === undefined || isNaN(value)) return "—";
    return (value * 100).toFixed(digits === undefined ? 1 : digits) + "%";
  }

  function bps(value) {
    if (value === null || value === undefined || isNaN(value)) return "—";
    return (value >= 0 ? "+" : "") + Number(value).toFixed(1);
  }

  function when(iso) {
    if (!iso) return "an unknown time";
    var stamp = new Date(iso);
    if (isNaN(stamp.getTime())) return iso;
    return stamp.toLocaleString("en-US", {
      month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
      timeZoneName: "short"
    });
  }

  function get(path) {
    return fetch(DATA + path, { cache: "no-cache" }).then(function (response) {
      if (!response.ok) throw new Error(path + ": HTTP " + response.status);
      return response.json();
    });
  }

  function signedPct(value, digits) {
    if (value === null || value === undefined || isNaN(value)) return "—";
    var numVal = Number(value) * 100;
    return (numVal >= 0 ? "+" : "") + numVal.toFixed(digits === undefined ? 1 : digits) + "%";
  }

  function price(value) {
    if (value === null || value === undefined || isNaN(value)) return "—";
    return "$" + Number(value).toFixed(2);
  }

  /* ----------------------------------------------------------- action board */

  function renderRegime(board) {
    var host = document.getElementById("regime-banner");
    if (!host) return;
    host.textContent = "";

    var regime = (board && board.regime) || null;
    if (!regime) {
      host.className = "regime-banner";
      host.appendChild(el("p", "empty", "Market regime unavailable."));
      return;
    }

    var stance = regime.stance || "unknown";
    host.className = "regime-banner " + stance;

    var top = el("div", "regime-top");
    top.appendChild(el("span", "stance-pill " + stance,
      "Market Regime: " + (regime.stance_label || stance)));

    if (regime.spy_close !== null && regime.spy_close !== undefined) {
      var metrics = el("div", "regime-metrics");
      metrics.appendChild(el("span", null,
        (regime.benchmark || "SPY") + " " + price(regime.spy_close)));
      metrics.appendChild(el("span", null, "1d " + signedPct(regime.spy_ret_1d)));
      metrics.appendChild(el("span", null, "5d " + signedPct(regime.spy_ret_5d)));
      if (regime.spy_sma20 !== null && regime.spy_sma20 !== undefined) {
        metrics.appendChild(el("span", null, "20-SMA " + price(regime.spy_sma20)));
      }
      if (regime.spy_sma50 !== null && regime.spy_sma50 !== undefined) {
        metrics.appendChild(el("span", null, "50-SMA " + price(regime.spy_sma50)));
      }
      if (regime.realized_vol_20d !== null && regime.realized_vol_20d !== undefined) {
        metrics.appendChild(el("span", null, "20d Vol " + pct(regime.realized_vol_20d, 1)));
      }
      top.appendChild(metrics);
    }
    host.appendChild(top);

    var counts = (board && board.counts) || {};
    var summaryText = (regime.guidance || "") +
      (counts.unique_tickers !== undefined
        ? " Clustered " + num(counts.raw_headlines) + " headline(s) into " +
          num(counts.unique_tickers) + " unique ticker(s)."
        : "");
    host.appendChild(el("p", "regime-guidance", summaryText.trim()));
  }

  function renderSetupCard(setup) {
    var card = el("article", "setup-card " + (setup.bucket || "watchlist"));

    var head = el("div", "setup-head");
    head.appendChild(el("span", "ticker", setup.ticker || "?"));
    head.appendChild(el("span", "company", setup.company || ""));

    var dirTagClass = setup.net_direction === "positive"
      ? "up"
      : (setup.net_direction === "negative" ? "down" : "");
    head.appendChild(el("span", "tag " + dirTagClass, setup.archetype || setup.event_type || "catalyst"));

    if (setup.materiality) {
      var matClass = setup.materiality === "high" ? "up" : (setup.materiality === "low" ? "warn" : "");
      head.appendChild(el("span", "tag " + matClass, setup.materiality + " materiality"));
    }
    if (setup.has_sec_filing) {
      head.appendChild(el("span", "tag sec", "SEC 8-K"));
    }
    if (setup.has_insider_cluster) {
      head.appendChild(el("span", "tag up", "Form 4 Insider Cluster"));
    }
    if (setup.has_activist_13d) {
      head.appendChild(el("span", "tag sec", "13D Activist"));
    }
    if (setup.has_dilution_risk) {
      head.appendChild(el("span", "tag down", "Dilution Risk"));
    }
    if (setup.story_count > 1) {
      head.appendChild(el("span", "tag",
        setup.story_count + " stories · " + setup.outlet_count + " outlet(s)"));
    }

    var conv = Number(setup.conviction || 0);
    var convClass = conv >= 65 ? "high" : (conv >= 45 ? "mid" : "low");
    head.appendChild(el("span", "conv-pill " + convClass, "Conviction " + conv + "/100"));
    card.appendChild(head);

    if (setup.lead_summary) {
      card.appendChild(el("p", "summary", setup.lead_summary));
    }

    var m = setup.market;
    var live = setup.live_quote;
    if ((m && m.last_close !== null && m.last_close !== undefined) ||
        (live && live.live_price !== null && live.live_price !== undefined)) {
      var strip = el("dl", "metrics-strip");
      var cells = [];
      if (live && live.live_price !== null && live.live_price !== undefined) {
        var sessLabel = (live.session_state || "live");
        cells.push([
          "Live (" + sessLabel + ")",
          price(live.live_price) + (live.gap_pct !== null && live.gap_pct !== undefined ? " " + signedPct(live.gap_pct) : ""),
          live.gap_pct > 0 ? "pos" : (live.gap_pct < 0 ? "neg" : "")
        ]);
      }
      if (m && m.last_close !== null && m.last_close !== undefined) {
        cells.push(["Close (" + (m.as_of_date || "") + ")", price(m.last_close), ""]);
        cells.push(["1d Move", signedPct(m.ret_1d), m.ret_1d > 0 ? "pos" : (m.ret_1d < 0 ? "neg" : "")]);
        cells.push(["5d vs SPY", signedPct(m.rs_5d_vs_spy), m.rs_5d_vs_spy > 0 ? "pos" : (m.rs_5d_vs_spy < 0 ? "neg" : "")]);
        cells.push(["Trend", m.trend_state || "—", m.trend_state === "uptrend" ? "pos" : (m.trend_state === "downtrend" ? "neg" : "")]);
        cells.push(["RVOL", m.rvol !== null && m.rvol !== undefined ? Number(m.rvol).toFixed(2) + "x" : "—", m.rvol >= 1.5 ? "pos" : ""]);
        cells.push(["ATR-14", m.atr_pct !== null && m.atr_pct !== undefined ? pct(m.atr_pct, 1) : "—", ""]);
        cells.push(["RSI-14", m.rsi_14 !== null && m.rsi_14 !== undefined ? Number(m.rsi_14).toFixed(0) : "—", ""]);
      }
      cells.forEach(function (c) {
        var box = el("div", "metric-cell");
        box.appendChild(el("dt", null, c[0]));
        box.appendChild(el("dd", c[2] || null, c[1]));
        strip.appendChild(box);
      });
      card.appendChild(strip);
    }

    var plan = setup.trade_plan;
    if (plan && setup.bucket === "actionable_long") {
      var planBox = el("div", "trade-plan");
      planBox.appendChild(el("p", "trade-plan-title",
        "Rules-Based Execution Checklist · Horizon " + (plan.horizon || "1–5d")));
      var entryP = el("p");
      entryP.appendChild(el("strong", null, "Entry Trigger: "));
      entryP.appendChild(document.createTextNode(plan.entry_trigger || "—"));
      planBox.appendChild(entryP);

      var riskP = el("p");
      riskP.appendChild(el("strong", null, "Invalidation / Stop: "));
      riskP.appendChild(document.createTextNode(plan.stop_label || "—"));
      riskP.appendChild(document.createTextNode("   ·   "));
      riskP.appendChild(el("strong", null, "2:1 Reference Target: "));
      riskP.appendChild(document.createTextNode(plan.target_label || "—"));
      planBox.appendChild(riskP);
      card.appendChild(planBox);
    }

    if (setup.why_now && setup.why_now.length && setup.bucket === "actionable_long") {
      var whyList = el("ul", "signal-list");
      setup.why_now.forEach(function (item) {
        whyList.appendChild(el("li", null, item));
      });
      card.appendChild(whyList);
    }

    if (setup.missing_confirmations && setup.missing_confirmations.length &&
        (setup.bucket === "watchlist" || setup.bucket === "filtered_noise")) {
      var missList = el("ul", "signal-list missing");
      setup.missing_confirmations.forEach(function (item) {
        missList.appendChild(el("li", null, "Missing / Reason: " + item));
      });
      card.appendChild(missList);
    }

    if (setup.risk_flags && setup.risk_flags.length) {
      var riskList = el("ul", "signal-list risk");
      setup.risk_flags.forEach(function (item) {
        riskList.appendChild(el("li", null, "Caution: " + item));
      });
      card.appendChild(riskList);
    }

    var source = el("p", "source");
    source.style.marginTop = "10px";
    var link = el("a", null, setup.lead_headline || "primary headline");
    link.href = setup.lead_url || "#";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    source.appendChild(link);
    if (setup.lead_publisher) {
      source.appendChild(document.createTextNode(" — " + setup.lead_publisher));
    }
    card.appendChild(source);

    if (setup.supporting && setup.supporting.length > 1) {
      var det = el("details", "supporting-details");
      det.appendChild(el("summary", null,
        "View all " + setup.supporting.length + " clustered headline(s)"));
      var ul = el("ul");
      setup.supporting.forEach(function (item) {
        var li = el("li");
        var a = el("a", null, item.headline || item.summary || "headline");
        a.href = item.url || "#";
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        li.appendChild(a);
        if (item.publisher) {
          li.appendChild(document.createTextNode(" — " + item.publisher));
        }
        if (item.is_recap) {
          li.appendChild(document.createTextNode(" [recap]"));
        }
        ul.appendChild(li);
      });
      det.appendChild(ul);
      card.appendChild(det);
    }

    return card;
  }

  function renderSecSignals(board) {
    var host = document.getElementById("sec-signals-panel");
    if (!host) return;
    host.textContent = "";

    var sigs = (board && board.sec_signals) || {};
    var clusters = sigs.insider_clusters || [];
    var activists = sigs.activist_13d || [];
    var dilutions = sigs.dilution_alerts || [];
    if (!clusters.length && !activists.length && !dilutions.length) {
      host.hidden = true;
      return;
    }

    host.hidden = false;
    host.className = "panel sec-signals-panel";
    host.appendChild(el("h3", "sub", "SEC Structural Signals (Last 14 Days)"));

    var ul = el("ul", "signal-list");
    clusters.forEach(function (c) {
      var li = el("li");
      li.appendChild(el("strong", null, "Form 4 Insider Cluster — " + c.ticker + ": "));
      li.appendChild(document.createTextNode(
        c.distinct_insiders + " insider(s) bought $" + num(Math.round(c.total_value_usd)) +
        " on the open market (latest " + c.latest_date + ") "
      ));
      if (c.source_url) {
        var a = el("a", null, "Form 4");
        a.href = c.source_url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        li.appendChild(a);
      }
      ul.appendChild(li);
    });
    activists.forEach(function (aItem) {
      var li = el("li");
      li.appendChild(el("strong", null, "Activist Stake — " + aItem.ticker + ": "));
      li.appendChild(document.createTextNode((aItem.summary || aItem.form) + " "));
      if (aItem.source_url) {
        var a = el("a", null, aItem.form || "13D");
        a.href = aItem.source_url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        li.appendChild(a);
      }
      ul.appendChild(li);
    });
    dilutions.forEach(function (dItem) {
      var li = el("li");
      li.appendChild(el("strong", null, "Dilution Alert — " + dItem.ticker + ": "));
      li.appendChild(document.createTextNode((dItem.summary || dItem.form) + " "));
      if (dItem.source_url) {
        var a = el("a", null, dItem.form || "SEC");
        a.href = dItem.source_url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        li.appendChild(a);
      }
      ul.appendChild(li);
    });
    host.appendChild(ul);
  }

  function renderActionBoard(board) {
    renderRegime(board);
    renderSecSignals(board);

    var tabsHost = document.getElementById("board-tabs");
    var listHost = document.getElementById("action-board");
    if (!tabsHost || !listHost) return;
    tabsHost.textContent = "";
    listHost.textContent = "";

    if (!board) {
      listHost.appendChild(el("p", "empty", "The Action Board could not be loaded."));
      return;
    }

    var buckets = [
      {
        key: "actionable_long",
        label: "Actionable Longs",
        items: board.actionable_long || [],
        empty: "No high-conviction long setups qualified in this window. Staying selective or in cash is a valid decision."
      },
      {
        key: "watchlist",
        label: "Watchlist",
        items: board.watchlist || [],
        empty: "No tickers waiting for confirmation."
      },
      {
        key: "avoid",
        label: "Avoid / Bearish",
        items: board.avoid || [],
        empty: "No negative catalysts flagged in this window."
      },
      {
        key: "filtered_noise",
        label: "Filtered Recaps & Noise",
        items: board.filtered_noise || [],
        empty: "No price recaps or routine notices filtered."
      }
    ];

    var activeKey = buckets[0].items.length ? "actionable_long"
      : (buckets[1].items.length ? "watchlist" : "avoid");

    function paint() {
      tabsHost.textContent = "";
      listHost.textContent = "";

      buckets.forEach(function (b) {
        var btn = el("button", "board-tab" + (b.key === activeKey ? " active" : ""));
        btn.type = "button";
        btn.setAttribute("role", "tab");
        btn.setAttribute("aria-selected", b.key === activeKey ? "true" : "false");
        btn.appendChild(document.createTextNode(b.label));
        btn.appendChild(el("span", "badge", b.items.length));
        btn.addEventListener("click", function () {
          activeKey = b.key;
          paint();
        });
        tabsHost.appendChild(btn);
      });

      var current = buckets.filter(function (b) { return b.key === activeKey; })[0];
      if (!current || !current.items.length) {
        var emptyPanel = el("div", "panel");
        emptyPanel.appendChild(el("p", "empty", current ? current.empty : "Nothing here."));
        listHost.appendChild(emptyPanel);
        return;
      }

      current.items.forEach(function (setup) {
        listHost.appendChild(renderSetupCard(setup));
      });
    }

    paint();
  }

  /* ------------------------------------------------------------- the events */

  function directionClass(direction) {
    if (direction === "positive") return "up";
    if (direction === "negative") return "down";
    return "flat";
  }

  function renderEvent(event) {
    var card = el("article", "event " + directionClass(event.direction));

    var row = el("div", "row");
    row.appendChild(el("span", "ticker", event.ticker || "?"));
    row.appendChild(el("span", "company", event.company || ""));

    var tag = el("span", "tag " + directionClass(event.direction),
      event.direction_plain || "no clear direction");
    row.appendChild(tag);

    if (event.event_plain) {
      row.appendChild(el("span", "tag", event.event_plain));
    }
    if (event.confidence !== undefined && event.confidence !== null) {
      row.appendChild(el("span", "conf", "confidence " + Number(event.confidence).toFixed(2)));
    }
    card.appendChild(row);

    if (event.summary) card.appendChild(el("p", "summary", event.summary));

    if (event.outcome_plain) {
      var measured = event.outcome_plain !== "waiting for the close";
      var outcome = el("p", "outcome" + (measured ? " measured" : ""), event.outcome_plain);
      card.appendChild(outcome);
    }

    var source = el("p", "source");
    var link = el("a", null, event.headline || event.quoted_sentence || "the headline");
    link.href = event.url || "#";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    source.appendChild(link);
    if (event.publisher) {
      source.appendChild(document.createTextNode(" — " + event.publisher));
    }
    card.appendChild(source);

    return card;
  }

  function renderEvents(payload) {
    var host = document.getElementById("event-list");
    host.textContent = "";

    var events = (payload && payload.events) || [];
    var rawCount = document.getElementById("raw-count");
    if (rawCount) {
      rawCount.textContent = events.length ? num(events.length) + " headlines" : "0 headlines";
    }
    if (!events.length) {
      host.appendChild(el("p", "empty",
        "Nothing has been flagged in this window yet."));
      return;
    }

    events.forEach(function (event) {
      host.appendChild(renderEvent(event));
    });
  }

  /* What the stocks did — the events the market has already answered.
   *
   * The cards above are the last day or two, and the market has not closed on
   * the days they point at yet, so they all read "waiting for the close".
   * This is the other half: the flagged events the market *has* answered,
   * with the move and the difference from the index. */
  function renderFollowThrough(payload) {
    var host = document.getElementById("follow-through");
    host.textContent = "";

    var rows = (payload && payload.follow_through) || [];
    if (!rows.length) {
      host.appendChild(el("p", "empty",
        "Nothing the system flagged has a measured move yet. The market has not had the " +
        "days it needs, and a move that has not happened is not a result."));
      return;
    }

    var beats = 0;
    var behind = 0;
    rows.forEach(function (row) {
      if (row.excess_1d === null || row.excess_1d === undefined) return;
      if (row.excess_1d > 0.003) beats += 1;
      else if (row.excess_1d < -0.003) behind += 1;
    });

    host.appendChild(el("p", "measure",
      "The last " + rows.length + " flagged event(s) the market has had time to answer. " +
      "Over one day, " + beats + " of them beat the index by more than the 0.3% band and " +
      behind + " fell behind it. Every flagged event counts separately, so a story several " +
      "headlines carried is counted several times."));

    var table = el("table");
    var head = el("tr");
    ["When", "Company", "What happened", "1 day", "Against the index", "5 days",
     "Against the index"]
      .forEach(function (label, index) {
        head.appendChild(el("th", index === 0 ? null : "num", label));
      });
    table.appendChild(head);

    rows.forEach(function (row) {
      var tr = el("tr");
      var when = (row.published_at || "").slice(0, 10) || "—";
      tr.appendChild(el("td", null, when));
      tr.appendChild(el("td", null, row.ticker + (row.company ? " — " + row.company : "")));
      tr.appendChild(el("td", null, row.summary || row.event_plain || "—"));
      tr.appendChild(el("td", "num", row.outcome_1d_plain || "—"));
      tr.appendChild(el("td", "num", row.against_index_1d_plain || "—"));
      tr.appendChild(el("td", "num", row.outcome_5d_plain || "—"));
      tr.appendChild(el("td", "num", row.against_index_5d_plain || "—"));
      table.appendChild(tr);
    });
    host.appendChild(table);
    host.appendChild(el("p", "note-small",
      "Against the index is the difference between the stock's move and the index's over the " +
      "same days. A move inside the 0.3% band is not a call in either direction — the same " +
      "band the evaluation harness uses."));
  }

  /* --------------------------------------------------------- the measurement */

  function horizonLabel(channel) {
    var horizon = Number(channel.horizon) === 5 ? "5 days" : "1 day";
    var label = "What the ranking did " + horizon + " after the event";
    if (channel.collection === "backfill") {
      label += " — one collection rule";
    } else if (channel.collection === "daily+backfill") {
      label += " — every headline collected";
    }
    return label;
  }

  /* Is the result established? Read from the numbers, not assumed.
   *
   * Two things have to hold: the interval has to sit on one side of zero, and
   * the p-value has to be under 0.05. Either one failing means the gap is
   * not established — and the page says *which* one failed, because "the
   * interval crosses zero" would be a false claim on a result whose interval
   * does not. */
  function significance(system) {
    if (!system) return { holds: false, reason: "there is nothing to read", known: false };

    var low = system.ci_low_bps;
    var high = system.ci_high_bps;
    var p = system.p_value;
    var known = low !== null && low !== undefined && high !== null && high !== undefined;
    var pKnown = p !== null && p !== undefined;
    var awayFromZero = known && ((low > 0 && high > 0) || (low < 0 && high < 0));
    var underFive = pKnown && p < 0.05;

    var reason = null;
    if (!known) {
      reason = "there is no interval to read";
    } else if (!awayFromZero) {
      reason = "the interval crosses zero";
    } else if (!pKnown) {
      reason = "the interval sits on one side of zero, but the shuffling test did not run";
    } else if (!underFive) {
      reason = "the interval sits on one side of zero, but the shuffling test puts it at p = " +
               Number(p).toFixed(2) + ", which is not under 0.05";
    }

    return { holds: !!(awayFromZero && underFive), reason: reason, known: known };
  }

  /* Was the ranking ahead of the baselines it was measured against? Also read
   * from the numbers — the page must not keep a claim the data has dropped. */
  function aheadOfBaselines(systems) {
    var learned = systems["SYS-LEARNED"];
    if (!learned || learned.mean_excess_bps === null ||
        learned.mean_excess_bps === undefined) {
      return null;
    }
    var names = ["SYS-FIXED", "B0", "B1", "B2", "B4"];
    var competitors = names
      .map(function (name) { return systems[name]; })
      .filter(function (system) {
        return system && system.mean_excess_bps !== null &&
               system.mean_excess_bps !== undefined;
      });
    if (!competitors.length) return null;
    return competitors.every(function (system) {
      return learned.mean_excess_bps > system.mean_excess_bps;
    });
  }

  function systemsTable(host, systems) {
    var names = [
      "SYS-SELECTIVE", "SYS-BOOSTED", "SYS-LEARNED", "SYS-FIXED",
      "B0", "B1", "B2", "B3", "B4"
    ];
    var rows = names.filter(function (name) { return systems[name]; });
    if (!rows.length) return;

    var table = el("table");
    var head = el("tr");
    ["System", "Picks", "Beat the index", "Mean excess (bps)", "95% interval", "p-value"]
      .forEach(function (label, index) {
        head.appendChild(el("th", index === 0 ? null : "num", label));
      });
    table.appendChild(head);

    rows.forEach(function (name) {
      var system = systems[name];
      var tr = el("tr", name.indexOf("SYS") === 0 ? "system" : null);
      tr.appendChild(el("td", null, system.label || name));
      tr.appendChild(el("td", "num", num(system.picks)));
      tr.appendChild(el("td", "num", pct(system.hit_rate)));
      tr.appendChild(el("td", "num", bps(system.mean_excess_bps)));
      tr.appendChild(el("td", "num",
        system.ci_low_bps === null || system.ci_low_bps === undefined
          ? "—" : bps(system.ci_low_bps) + " to " + bps(system.ci_high_bps)));
      tr.appendChild(el("td", "num",
        system.p_value === null || system.p_value === undefined
          ? "—" : Number(system.p_value).toFixed(2)));
      table.appendChild(tr);
    });
    host.appendChild(table);
  }

  function archetypesTable(host, archetypes) {
    if (!archetypes || !archetypes.length) return;
    host.appendChild(el("h3", "sub", "Out-of-sample archetype breakdown (net of 10 bps slippage)"));
    var table = el("table");
    var head = el("tr");
    ["Archetype", "Events", "Hit rate", "Net excess (bps)", "95% interval (net)", "Verified?"]
      .forEach(function (label, index) {
        head.appendChild(el("th", index === 0 ? null : "num", label));
      });
    table.appendChild(head);

    archetypes.slice(0, 10).forEach(function (row) {
      var tr = el("tr", row.verified ? "system" : null);
      tr.appendChild(el("td", null, row.archetype));
      tr.appendChild(el("td", "num", num(row.count)));
      tr.appendChild(el("td", "num", pct(row.hit_rate)));
      tr.appendChild(el("td", "num", bps(row.net_excess_bps)));
      tr.appendChild(el("td", "num",
        row.ci_low_bps === null || row.ci_low_bps === undefined
          ? "—" : bps(row.ci_low_bps) + " to " + bps(row.ci_high_bps)));
      tr.appendChild(el("td", "num", row.verified ? "yes" : "no"));
      table.appendChild(tr);
    });
    host.appendChild(table);
  }

  function renderPaperLedger(payload) {
    var host = document.getElementById("paper-ledger");
    if (!host) return;
    host.textContent = "";

    var s = (payload && payload.summary) || null;
    var trades = (payload && payload.trades) || [];
    if (!s || !trades.length) {
      host.appendChild(el("p", "empty",
        "No simulated paper trades recorded yet. Actionable Long setups are logged daily and marked against subsequent OHLC bars."));
      return;
    }

    var kpis = el("dl", "counts");
    var entries = [
      ["Closed / Open", num(s.closed_trades) + " / " + num(s.open_trades)],
      ["Win Rate", s.win_rate !== null && s.win_rate !== undefined ? pct(s.win_rate) : "—"],
      ["Avg Net Excess", s.avg_net_excess_bps !== null && s.avg_net_excess_bps !== undefined ? bps(s.avg_net_excess_bps) + " bps" : "—"],
      ["Avg R-Multiple", s.avg_r_multiple !== null && s.avg_r_multiple !== undefined ? (s.avg_r_multiple >= 0 ? "+" : "") + Number(s.avg_r_multiple).toFixed(2) + "R" : "—"],
      ["Targets / Stops", num(s.target_hits) + " / " + num(s.stop_hits)]
    ];
    entries.forEach(function (entry) {
      var group = el("div");
      group.appendChild(el("dt", null, entry[0]));
      group.appendChild(el("dd", null, entry[1]));
      kpis.appendChild(group);
    });
    host.appendChild(kpis);

    var table = el("table");
    table.style.marginTop = "16px";
    var head = el("tr");
    ["Signal", "Ticker", "Archetype", "Status", "Entry", "Exit", "Net vs SPY", "R"]
      .forEach(function (label, index) {
        head.appendChild(el("th", index >= 4 ? "num" : null, label));
      });
    table.appendChild(head);

    trades.slice(0, 20).forEach(function (t) {
      var tr = el("tr");
      tr.appendChild(el("td", null, t.signal_date || "—"));
      tr.appendChild(el("td", null, t.ticker || "—"));
      tr.appendChild(el("td", null, t.archetype || "—"));
      tr.appendChild(el("td", null, (t.status || "pending").replace("_", " ")));
      tr.appendChild(el("td", "num", t.entry_price !== null && t.entry_price !== undefined ? price(t.entry_price) : "—"));
      tr.appendChild(el("td", "num", t.exit_price !== null && t.exit_price !== undefined ? price(t.exit_price) : "—"));
      tr.appendChild(el("td", "num",
        t.net_excess_bps !== null && t.net_excess_bps !== undefined ? bps(t.net_excess_bps) + " bps" : "—"));
      tr.appendChild(el("td", "num",
        t.r_multiple !== null && t.r_multiple !== undefined
          ? (t.r_multiple >= 0 ? "+" : "") + Number(t.r_multiple).toFixed(2) + "R"
          : "—"));
      table.appendChild(tr);
    });
    host.appendChild(table);
  }

  function renderChannel(host, channel) {
    var systems = channel.systems || {};
    var learned = systems["SYS-LEARNED"];
    var verdict = significance(learned);
    var window_ = channel.window || {};

    host.appendChild(el("p", "verdict" + (verdict.holds ? " holds" : " null"),
      verdict.holds ? "A result that holds up" : "A null result, published as one"));

    var measure = el("p", "measure");
    measure.appendChild(document.createTextNode(
      "On the " + (channel.channel_label || channel.channel || "filings") +
      " channel, over " + (window_.report_start || "?") + " to " + (window_.report_end || "?") +
      " — a window the ranking was never tuned on — the system made "));
    if (learned) {
      measure.appendChild(document.createTextNode(
        num(learned.picks) + " picks. " + pct(learned.hit_rate) +
        " of them beat the index by more than 0.3%. The average excess return was " +
        bps(learned.mean_excess_bps) + " bps (95% interval " +
        bps(learned.ci_low_bps) + " to " + bps(learned.ci_high_bps) + " bps)."));
    }
    if (learned && learned.p_value !== undefined && learned.p_value !== null) {
      measure.appendChild(document.createTextNode(
        " A test that shuffles the returns and hands them back to the picks puts that at p = " +
        Number(learned.p_value).toFixed(2) + "."));
    }
    host.appendChild(measure);

    systemsTable(host, systems);

    dependenceTable(host, systems);

    archetypesTable(host, channel.archetypes);

    var ahead = aheadOfBaselines(systems);
    if (ahead !== null) {
      host.appendChild(el("p", "note-small",
        (ahead
          ? "The ranking's average excess return was ahead of every baseline it was measured against."
          : "The ranking's average excess return was not ahead of every baseline it was measured against.") +
        (verdict.holds
          ? " The gap is established: the interval sits on one side of zero and the p-value is under 0.05."
          : " The gap is not established — " + verdict.reason +
            " — and it is published rather than buried.")));
    }
  }

  /* The same picks, measured so the dependence between them is respected.
   *
   * The table above treats every pick as an unrelated observation. It is not:
   * the same company files again next week, and the market moves in runs. So
   * the interval below resamples whole companies and the p-value below
   * permutes returns inside a trading week, keeping the market's runs intact.
   * Both are harder to beat than the plain versions, and both are shown. */
  function dependenceTable(host, systems) {
    var rows = Object.keys(systems).filter(function (name) {
      var system = systems[name];
      return system.ci_low_bps_clustered !== undefined &&
             system.ci_low_bps_clustered !== null;
    });
    if (!rows.length) return;

    host.appendChild(el("h3", "sub", "The same picks, measured so the dependence between them is respected"));
    var table = el("table");
    var head = el("tr");
    ["System", "95% interval, resampling whole companies", "p-value, shuffling inside a trading week"]
      .forEach(function (label, index) {
        head.appendChild(el("th", index === 0 ? null : "num", label));
      });
    table.appendChild(head);

    rows.forEach(function (name) {
      var system = systems[name];
      var tr = el("tr", name.indexOf("SYS") === 0 ? "system" : null);
      tr.appendChild(el("td", null, system.label || name));
      tr.appendChild(el("td", "num",
        bps(system.ci_low_bps_clustered) + " to " + bps(system.ci_high_bps_clustered)));
      tr.appendChild(el("td", "num",
        system.p_value_block === null || system.p_value_block === undefined
          ? "—" : Number(system.p_value_block).toFixed(2)));
      table.appendChild(tr);
    });
    host.appendChild(table);
    host.appendChild(el("p", "note-small",
      "The table above resamples each pick on its own, which treats a thousand picks as a " +
      "thousand unrelated observations. These are the same picks measured so the dependence " +
      "between them is kept: the interval resamples whole companies, and the shuffling test " +
      "permutes returns inside a trading week, so the market's runs stay intact. Both are " +
      "harder to beat than the plain versions."));
  }

  function renderEvaluation(payload) {
    var host = document.getElementById("evaluation");
    host.textContent = "";

    if (!payload) {
      host.appendChild(el("p", "empty",
        "The measurement is being re-run. The full results are in the repository."));
      return;
    }

    var channels = payload.channels || [];
    if (!channels.length) {
      host.appendChild(el("p", "empty", "The measurement is being re-run."));
      return;
    }

    var headlines = channels.filter(function (channel) { return channel.role === "headline"; });
    var previews = channels.filter(function (channel) { return channel.role !== "headline"; });

    if (!headlines.length) {
      host.appendChild(el("p", "verdict preview", "Preview — not yet a measurement"));
      host.appendChild(el("p", "note-small",
        "Neither channel has enough history for a train/report split yet. The measurement " +
        "appears here as soon as the corpus can carry one."));
      return;
    }

    headlines.forEach(function (channel, index) {
      if (index > 0) host.appendChild(el("hr", "rule"));
      host.appendChild(el("h3", "sub", horizonLabel(channel)));
      renderChannel(host, channel);
    });

    if (previews.length) {
      /* A preview is a window that produced too few picks — and there are two
       * reasons for that, and they are not the same thing. If nothing was
       * fitted, the train window was too small. If something was fitted, the
       * report window is simply too young: the market has not got to the end
       * of the horizon yet. The page says which, because the two call for
       * different things to be true. */
      var rows = 0;
      var fitted = false;
      var trainRows = 0;
      var days = 0;
      var horizon = 1;
      previews.forEach(function (channel) {
        if (channel.report_rows && channel.report_rows > rows) rows = channel.report_rows;
        if (channel.fitted) fitted = true;
        if (channel.train_rows && channel.train_rows > trainRows) trainRows = channel.train_rows;
        if (channel.report_days && channel.report_days > days) days = channel.report_days;
        horizon = channel.horizon;
      });
      host.appendChild(el("hr", "rule"));
      if (fitted) {
        host.appendChild(el("h3", "sub", "A horizon the market has not reached yet"));
        host.appendChild(el("p", "measure",
          "The news channel's " + horizon + "-day horizon holds " + num(rows) +
          " measurable events in a report window that is " + num(days) +
          " trading days old. A " + horizon + "-day return needs " + horizon +
          " trading days after the event to exist, so nothing in that window has been " +
          "measured yet. The train window holds " + num(trainRows) + " measurable events, so " +
          "this horizon becomes a measurement as the report window grows — it is empty because " +
          "the market has not got there yet, not because the pipeline produced nothing."));
      } else {
        host.appendChild(el("h3", "sub", "The news channel — a preview, not a measurement"));
        host.appendChild(el("p", "measure",
          "The news channel is younger than the filings channel: " + num(rows) +
          " candidate rows in its report window so far. The harness will not fit a ranking " +
          "until it has 200 measured events to train on, so there is nothing to measure here " +
          "yet. Its window is re-cut as the corpus grows, and this line becomes a measurement " +
          "in its own right once the corpus can carry one."));
      }
    }

    host.appendChild(el("p", "note-small",
      "B0 is a random name from the ones mentioned that day, averaged over many draws. " +
      "B1 is every name mentioned, equally weighted. B2 is plain sentiment scoring on the " +
      "headline. B3 is the index over the same window. B4 is an equal-weighted basket of " +
      "the whole watchlist, held over the same window — it is the control for the weighting " +
      "question, because B0 and B1 are equal-weighted baskets too, so if B4 lands near them " +
      "their number was about the way the basket was built rather than about the events. " +
      "B4 is this project's own watchlist measured against the index, not a claim about " +
      "equal-weight investing: the watchlist is today's membership and carries that " +
      "survivorship, and it is compared with a cap-weighted index. The ranking was measured " +
      "against every one of them, and the answer is published whatever it is."));
  }

  /* ------------------------------------------------------------ extraction */

  function renderExtraction(payload) {
    var host = document.getElementById("extraction");
    host.textContent = "";

    if (!payload) {
      host.appendChild(el("p", "empty",
        "The hand-labelled sample is being scored. The full numbers are in the repository."));
      return;
    }

    var sample = payload.label_sample || {};
    var rows = payload.extractors || [];
    if (!rows.length) {
      host.appendChild(el("p", "empty",
        "No extraction has been scored against the hand-labelled sample yet."));
      return;
    }

    rows.forEach(function (row, index) {
      if (index > 0) host.appendChild(el("hr", "rule"));
      host.appendChild(el("h3", "sub", row.extractor));

      var called = (row.true_positive || 0) + (row.false_positive || 0);
      var real = (row.true_positive || 0) + (row.false_negative || 0);

      var list = el("dl", "counts");
      [
        ["Precision — of the headlines it called events, how many were",
         pct(row.precision) + " (" + num(row.true_positive) + " of " + num(called) + ")"],
        ["Recall — of the real events, how many it caught",
         pct(row.recall) + " (" + num(row.true_positive) + " of " + num(real) + ")"],
        ["Right company, when it was an event",
         pct(row.ticker_accuracy) + " (" + num(row.ticker_hits) + " of " + num(row.ticker_labelled) + ")"]
      ].forEach(function (entry) {
        list.appendChild(el("dt", null, entry[0]));
        list.appendChild(el("dd", null, entry[1]));
      });
      host.appendChild(list);
    });

    host.appendChild(el("p", "note-small",
      "Scored against " + num(sample.labelled) + " headlines a person labelled by hand, " +
      num(sample.true_events) + " of them real events. Read the counts, not the percentages: " +
      "one headline being judged differently moves the rate by several points."));
  }

  /* ----------------------------------------------------------------- counts */

  function renderCounts(payload) {
    var host = document.getElementById("counts");
    host.textContent = "";
    if (!payload) return;

    var news = payload.news || {};
    var filings = payload.filings || {};

    var list = el("dl", "counts");
    var entries = [
      ["Headlines collected", num(news.headlines)],
      ["Headlines read by the model", num(news.headlines_read)],
      ["Events flagged", num(news.events_flagged)],
      ["SEC filings", num(filings.filings)],
      ["Measured outcomes", num(filings.measured_outcomes)],
      ["Daily price bars", num(filings.daily_price_bars)]
    ];
    entries.forEach(function (entry) {
      var group = el("div");
      group.appendChild(el("dt", null, entry[0]));
      group.appendChild(el("dd", null, entry[1]));
      list.appendChild(group);
    });
    host.appendChild(list);
    host.appendChild(el("p", "note-small",
      "Published " + when(payload.generated_at) + "."));
  }

  /* ------------------------------------------------------------- features */

  /* What each feature of the learned ranker is worth to it.
   *
   * Measured by leaving the feature out and refitting, on the train window
   * only — so this is a picture of the model, not a measurement of it. The
   * measurement lives in the evaluation panel above, on the held-out window. */
  function renderFeatures(payload) {
    var host = document.getElementById("features");
    host.textContent = "";
    if (!payload) return;

    var channels = payload.channels || [];
    var fitted = channels.filter(function (channel) { return channel.fitted; });
    if (!fitted.length) {
      host.appendChild(el("p", "empty",
        "The decomposition is being run. It is written in the repository."));
      return;
    }

    fitted.forEach(function (channel) {
      var label = channel.channel === "news" ? "news" : "SEC filings";
      var heading = label + ", " + channel.horizon + "-day";
      if (channel.collection === "backfill") heading += " (backfilled headlines only)";
      host.appendChild(el("h3", "sub", "What each feature is worth — " + heading));

      var table = el("table");
      var head = el("tr");
      ["Feature", "Contribution (bps)", "95% interval", "Established?"]
        .forEach(function (name, index) {
          head.appendChild(el("th", index === 0 ? null : "num", name));
        });
      table.appendChild(head);

      channel.features.forEach(function (row) {
        var tr = el("tr");
        tr.appendChild(el("td", null, row.feature));
        tr.appendChild(el("td", "num", bps(row.contribution_bps)));
        tr.appendChild(el("td", "num",
          bps(row.ci_low_bps) + " to " + bps(row.ci_high_bps)));
        tr.appendChild(el("td", "num", row.established ? "yes" : "no"));
        table.appendChild(tr);
      });
      host.appendChild(table);
      host.appendChild(el("p", "note-small",
        "Measured on the train window (" + num(channel.rows) + " measurable events, " +
        "full model " + bps(channel.base_objective_bps) + " bps). The contribution is the " +
        "fall in the train window's top-decile excess return when the feature is left out " +
        "and the whole model is refitted; the interval resamples whole days, because picks " +
        "within a day are not independent. **Established** means the interval sits on one " +
        "side of zero."));
    });

    host.appendChild(el("p", "note-small",
      "This is a description of the model on the window it was fitted on, not a " +
      "measurement of whether it works. A negative contribution means the model does " +
      "better without the feature on its own training data, which usually means the " +
      "feature was helping it memorise rather than generalise. Whether the ranker works is " +
      "answered in the measurement above, on the window it was never fitted on."));
  }

  /* ------------------------------------------------------------------- boot */

  function boot() {
    get("events.json").then(function (payload) {
      renderEvents(payload);
      renderFollowThrough(payload);
      if (payload && payload.action_board) {
        renderActionBoard(payload.action_board);
      } else {
        get("board.json").then(renderActionBoard).catch(function () {
          renderActionBoard(null);
        });
      }
      var host = document.getElementById("published");
      host.textContent = "Published " + when(payload && payload.generated_at);
    }).catch(function (error) {
      var host = document.getElementById("event-list");
      host.textContent = "";
      host.appendChild(el("p", "empty",
        "The events could not be loaded (" + error.message + "). The data is in the repository."));
      renderFollowThrough(null);
      renderActionBoard(null);
      document.getElementById("published").textContent = "Published";
    });

    get("summary.json").then(renderCounts).catch(function () {
      var host = document.getElementById("counts");
      host.textContent = "";
      host.appendChild(el("p", "empty", "The counts could not be loaded."));
    });

    get("evaluation.json").then(renderEvaluation).catch(function () {
      renderEvaluation(null);
    });

    get("extraction.json").then(renderExtraction).catch(function () {
      renderExtraction(null);
    });

    get("features.json").then(renderFeatures).catch(function () {
      renderFeatures(null);
    });

    get("paper.json").then(renderPaperLedger).catch(function () {
      renderPaperLedger(null);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
