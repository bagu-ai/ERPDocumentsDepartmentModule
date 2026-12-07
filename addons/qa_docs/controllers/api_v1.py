# -*- coding: utf-8 -*-
"""资料部前端接口层：/api/v1/docs/*

约定
----
1. 一律 JSON：成功 {"ok": true, "data": ...}；失败 {"ok": false, "error": {"code", "message"}}。
2. 认证走 Odoo 原生会话：前端先 POST /web/session/authenticate（{db, login, password}）
   拿 session_id cookie，之后同源带 cookie 调本接口。未登录时 Odoo 自身会 303 到
   /web/login，前端遇到 303/401 就回登录页。
3. 权限完全走 ORM（ACL + 记录规则），本层不放行任何越权读取；写操作同样以当前用户身份执行。
4. 契约文档：docs/contracts/module-api.md。改接口先改契约。
"""
import base64
import functools
import hashlib
import io
import json
import logging
import os
import re
import sys
import tempfile
import uuid

from odoo import fields, http
from odoo.tools import config as odoo_config
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request

from ..services import base_ocr as ocr_service, formula_sheet
from ..services.docx_writer import pct as pct_service

_logger = logging.getLogger(__name__)

API = "/api/v1/docs"
PAGE_SIZE_MAX = 200


# --------------------------------------------------------------------------- #
# 基础设施
# --------------------------------------------------------------------------- #
CHOOSE_PAGE = '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>__TITLE__</title><style>\nbody{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#f4f5f7;margin:0;padding:24px;color:#222}\n.card{max-width:820px;margin:0 auto;background:#fff;border-radius:10px;box-shadow:0 2px 10px rgba(0,0,0,.08);padding:24px}\nh2{margin:0 0 4px}.hint{color:#777;font-size:13px;margin-bottom:18px}\n.item{display:block;text-decoration:none;color:inherit;border:1px dashed #cfd6df;border-radius:9px;padding:16px;margin:10px 0;transition:.15s;cursor:pointer;background:#fbfcfd}\n.item:hover{border-color:#7c4dff;box-shadow:0 2px 8px rgba(124,77,255,.15)}\n.item.over{border-color:#7c4dff;border-style:solid;background:#f6f2ff}\n.item .t{font-size:15px;font-weight:600;color:#2a3342}\n.item .d{font-size:12px;color:#7b8594;margin-top:4px}\n.item .drop{font-size:12px;color:#7c4dff;margin-top:6px}\n#msg{margin-top:12px;font-size:13px}.ok{color:#1a7f37}.err{color:#c62828}\n.pslot{flex:1 1 200px;border:1px dashed #cfd6df;border-radius:8px;padding:12px;text-align:center;font-size:12px;color:#7b8594;cursor:pointer;background:#fff;margin-top:10px}\n.pslot.over{border-color:#7c4dff;background:#f3efff}\n.pslot.done{border-style:solid;border-color:#2e9e5b;background:#f2fbf5;color:#1a7f37}\n.pslots{display:flex;gap:10px;flex-wrap:wrap}\n.pgo{margin-top:10px;padding:8px 16px;border:0;border-radius:6px;background:#7c4dff;color:#fff;cursor:pointer}\n.pgo:disabled{background:#c3c8d0;cursor:not-allowed}\na.back{color:#7c4dff;font-size:13px}\n.row{display:flex;align-items:center;gap:10px;margin:10px 0 4px}\n.row label{font-size:13px;color:#555}\n</style></head><body><div class="card">\n<h2>__TITLE__</h2><div class="hint">作业单：__WORK__ · 把文件直接拖到下面卡片上，或点卡片进入上传页</div>\n__EXTRA__\n__ITEMS__\n<div id="toast" style="display:none;position:fixed;left:50%;top:14px;transform:translateX(-50%);background:#1f2a37;color:#fff;padding:10px 18px;border-radius:8px;font-size:13px;z-index:99;box-shadow:0 6px 20px rgba(0,0,0,.2)"></div>\n<div id="msg"></div>\n<div style="margin-top:16px"><a class="back" href="/web#id=__ID__&amp;model=qa.doc.batch&amp;view_type=form">返回作业单</a></div>\n</div>\n<script>\n(function(){\n  var BACK = "/web#id=__ID__&model=qa.doc.batch&view_type=form";\n  var msg = document.getElementById("msg");\n  var toastEl = document.getElementById("toast");\n  function toast(text, ok){\n    if (!toastEl) { return; }\n    toastEl.style.display = "block";\n    toastEl.style.background = ok === false ? "#b3261e" : "#1f2a37";\n    toastEl.textContent = text;\n  }\n  var pendingFile = null;\n  var formulaDone = false;\n  var coaBusy = false;\n  var baseCard = null;\n  document.querySelectorAll(".item").forEach(function(el){\n    if (!baseCard && (el.getAttribute("data-upload") || "").indexOf("/base/import") >= 0) {\n      baseCard = el;\n    }\n    var link = el.getAttribute("data-link") || "";\n    el.addEventListener("click", function(ev){ if (ev.target.tagName !== "INPUT") { window.location.href = link; } });\n    var up = el.getAttribute("data-upload");\n    if (!up) { return; }\n    var pair = /\\/coa$/.test(up);\n    if (pair) { initPair(el, up); }\n    el.addEventListener("dragover", function(e){ e.preventDefault(); el.classList.add("over"); });\n    el.addEventListener("dragleave", function(){ el.classList.remove("over"); });\n    el.addEventListener("drop", async function(e){\n      e.preventDefault(); el.classList.remove("over");\n      var list = Array.prototype.slice.call(e.dataTransfer.files || []);\n      if (!list.length || pair) { return; }\n      await upload(list[0]);\n    });\n    async function upload(f, extra){\n      pendingFile = f || pendingFile;\n      if (up.indexOf("/formula/import") >= 0) {\n        var codeEl = document.getElementById("code");\n        if (!codeEl || !(codeEl.value || "").trim()) {\n          toast("先填「香精编号」再拖成分表（两个都有才导入）", false);\n          msg.className = "err";\n          msg.textContent = "先填香精编号（顶部第一个输入框），再拖成分表。";\n          if (codeEl) { codeEl.focus(); }\n          return;\n        }\n      }\n      var fd = new FormData(); fd.append("file", pendingFile);\n      if (extra) { Object.keys(extra).forEach(function(k){ fd.append(k, extra[k]); }); }\n      var mk = document.getElementById("market"); if (mk) { fd.append("market", mk.value); }\n      if (up.indexOf("/formula/import") >= 0) {\n        var pv = document.getElementById("preview");\n        fd.append("apply", (pv && pv.checked) ? "0" : "1");\n        var code = document.getElementById("code"); if (code && code.value) { fd.append("flavor_code", code.value); }\n        var lot = document.getElementById("lot"); if (lot && lot.value) { fd.append("lot_no", lot.value); }\n        var dt = document.getElementById("date"); if (dt && dt.value) { fd.append("production_date", dt.value); }\n      }\n      msg.className = ""; msg.textContent = "正在上传并执行…";\n      toast("正在上传…（解析成分表可能要几十秒）");\n      try {\n        var res = await fetch(up, { method:"POST", body: fd, credentials:"same-origin" });\n        var data = await res.json().catch(function(){ return {}; });\n        var blocks = (data.data && data.data.ambiguous_blocks) || data.blocks || null;\n        if (data.ok && blocks && blocks.length) {\n          toast("配方有多套，认不出：请在上面填香精编号再拖一次", false);\n          showBlocks(blocks);\n        } else if (data.ok) {\n          msg.className = "ok";\n          msg.textContent = "成功：" + JSON.stringify(data.data || {}).slice(0, 160);\n          if (up.indexOf("/formula/import") >= 0) {\n            formulaDone = true;\n            toast("成分表已导入；把两张记录表也拖进来，齐了自动出 CoA 并返回作业单", true);\n            msg.textContent = "成分表已导入。接下来把图一/图二拖到记录表卡片，齐了自动出 CoA。";\n            if (typeof window.__tryAutoCoa === "function") { window.__tryAutoCoa(); }\n            return;\n          }\n          toast("上传成功，正在回作业单…", true);\n          setTimeout(function(){ window.location.href = BACK; }, 1500);\n        } else {\n          msg.className = "err";\n          msg.textContent = "失败：" + ((data.error && (data.error.message || (data.error.data && data.error.data.message))) || res.status);\n          toast("失败：" + ((data.error && (data.error.message || (data.error.data && data.error.data.message))) || res.status), false);\n        }\n      } catch (err) { msg.className = "err"; msg.textContent = "网络错误：" + err; toast("网络错误：" + err, false); }\n    }\n    function initPair(el, up){\n      var files = {};\n      var wrap = document.createElement("div"); wrap.className = "pslots";\n      ["图一", "图二"].forEach(function(k){\n        var slot = document.createElement("div");\n        slot.className = "pslot";\n        slot.setAttribute("data-k", k);\n        slot.innerHTML = "<b>" + k + "</b> · " + (k === "图一" ? "检测记录表" : "标识记录表") + "<div class=\\"fn\\" style=\\"margin-top:4px\\">拖入或点我选图</div>";\n        wrap.appendChild(slot);\n        slot.addEventListener("click", function(ev){\n          ev.stopPropagation();\n          var inp = document.createElement("input"); inp.type = "file"; inp.accept = "image/*";\n          inp.onchange = function(){ if (inp.files && inp.files[0]) { files[k] = inp.files[0]; render(); } };\n          inp.click();\n        });\n        ["dragenter","dragover"].forEach(function(t){ slot.addEventListener(t, function(ev){ ev.preventDefault(); ev.stopPropagation(); slot.classList.add("over"); }); });\n        ["dragleave","drop"].forEach(function(t){ slot.addEventListener(t, function(ev){ ev.preventDefault(); ev.stopPropagation(); slot.classList.remove("over"); }); });\n        slot.addEventListener("drop", function(ev){\n          var f = ev.dataTransfer.files && ev.dataTransfer.files[0];\n          if (f) { files[k] = f; render(); }\n        });\n      });\n      el.appendChild(wrap);\n      var btn = document.createElement("button"); btn.className = "pgo"; btn.type = "button"; btn.textContent = "上传并执行"; btn.disabled = true;\n      el.appendChild(btn);\n      function render(){\n        ["图一", "图二"].forEach(function(k){\n          var slot = wrap.querySelector(".pslot[data-k=\\"" + k + "\\"]");\n          var f = files[k];\n          slot.classList.toggle("done", !!f);\n          slot.querySelector(".fn").textContent = f ? (f.name + " · 已就绪") : "拖入或点我选图";\n        });\n        btn.disabled = !(files["图一"] && files["图二"]);\n        if (typeof window.__tryAutoCoa === "function") { window.__tryAutoCoa(); }\n        if (formulaDone && files["图一"] && files["图二"] && !coaBusy) { toast("两张齐了，正在自动出 CoA…", true); }\n      }\n      window.__tryAutoCoa = function(){\n        if (coaBusy || !formulaDone) { return; }\n        if (!(files["图一"] && files["图二"])) { return; }\n        if (btn.disabled) { btn.disabled = false; }\n        coaBusy = true;\n        btn.click();\n      };\n      var autoAttempts = 0, autoNextAt = 0;\n      setInterval(function(){\n        if (coaBusy || !formulaDone) { return; }\n        if (!(files["图一"] && files["图二"])) { return; }\n        if (Date.now() < autoNextAt) { return; }\n        if (autoAttempts >= 6) { return; }\n        window.__tryAutoCoa();\n      }, 500);\n      btn.addEventListener("click", async function(ev){\n        ev.stopPropagation();\n        coaBusy = true;\n        autoAttempts = 0; autoNextAt = 0;\n        btn.disabled = true; msg.className = ""; msg.textContent = "正在识别两张记录表（OCR 要几十秒）…";\n        toast("正在识别两张记录表…");\n        try {\n          var fd = new FormData(); fd.append("lab", files["图一"]); fd.append("ident", files["图二"]);\n          var res = await fetch(up, { method:"POST", body: fd, credentials:"same-origin" });\n          var data = await res.json().catch(function(){ return {}; });\n          if (data.ok) {\n            msg.className = "ok"; msg.textContent = "CoA 已生成，正在回作业单…";\n            setTimeout(function(){ window.location.href = BACK; }, 1200);\n          } else {\n            autoAttempts += 1;\n            autoNextAt = Date.now() + Math.min(30000, 3000 * Math.pow(2, autoAttempts - 1));\n            msg.className = "err";\n            msg.textContent = "失败：" + ((data.error && (data.error.message || (data.error.data && data.error.data.message))) || res.status)\n              + (autoAttempts < 6 ? "（第 " + autoAttempts + " 次失败，" + Math.round((autoNextAt - Date.now())/1000) + " 秒后自动重试）" : "（已自动重试 6 次，请检查图片后点按钮重试）");\n            toast("记录表识别失败", false);\n            coaBusy = false;\n            btn.disabled = autoAttempts >= 6;\n          }\n        } catch (err) { msg.className = "err"; msg.textContent = "网络错误：" + err; coaBusy = false; btn.disabled = false; }\n      });\n      render();\n    }\n  });\n  document.addEventListener("paste", function(ev){\n    if (!baseCard) { return; }\n    var items = (ev.clipboardData && ev.clipboardData.items) || [];\n    for (var i = 0; i < items.length; i++) {\n      if (items[i].type && items[i].type.indexOf("image/") === 0) {\n        var f = items[i].getAsFile();\n        if (f) { acceptOn(baseCard, f); }\n      }\n    }\n  });\n  function acceptOn(el, f){\n    var up = el.getAttribute("data-upload");\n    if (!up) { return; }\n    msg.className = ""; msg.textContent = "正在识别粘贴的图片…";\n    var fd = new FormData(); fd.append("file", f);\n    var mk = document.getElementById("market"); if (mk) { fd.append("market", mk.value); }\n    fetch(up, { method:"POST", body: fd, credentials:"same-origin" })\n      .then(function(r){ return r.json(); })\n      .then(function(data){\n        if (data.ok) {\n          msg.className = "ok"; msg.textContent = "成功：" + JSON.stringify(data.data || {}).slice(0, 160);\n          setTimeout(function(){ window.location.href = BACK; }, 1200);\n        } else {\n          msg.className = "err";\n          msg.textContent = "失败：" + ((data.error && data.error.message) || "未知错误");\n        }\n      })\n      .catch(function(err){ msg.className = "err"; msg.textContent = "网络错误：" + err; });\n  }\n})();\n</script></body></html>'
COA_PAGE = '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>两张记录表 → CoA</title><style>\nbody{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#f4f5f7;margin:0;padding:24px;color:#222}\n.card{max-width:860px;margin:0 auto;background:#fff;border-radius:10px;box-shadow:0 2px 10px rgba(0,0,0,.08);padding:24px}\nh2{margin:0 0 4px;font-size:20px}.hint{color:#777;font-size:13px;margin-bottom:18px}\n.slots{display:flex;gap:14px;flex-wrap:wrap}\n.slot{flex:1 1 320px;border:2px dashed #a9b4c2;border-radius:10px;padding:18px;min-height:170px;background:#fafbfc;cursor:pointer;transition:.15s;display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center}\n.slot.over{border-color:#7c4dff;background:#f3efff}\n.slot.done{border-style:solid;border-color:#2e9e5b;background:#f2fbf5}\n.slot .label{font-size:14px;font-weight:600;color:#2a3342;margin-bottom:4px}\n.slot .tip{font-size:12px;color:#8a94a3}\n.slot .fname{font-size:13px;color:#1a7f37;margin-top:8px;word-break:break-all}\n.bar{display:flex;align-items:center;gap:12px;margin-top:18px}\nbutton{padding:10px 20px;border:0;border-radius:6px;background:#7c4dff;color:#fff;font-size:14px;cursor:pointer}\nbutton:disabled{background:#c3c8d0;cursor:not-allowed}\na{color:#7c4dff;font-size:13px}\n#msg{margin-top:14px;font-size:13px}.ok{color:#1a7f37}.err{color:#c62828}\n</style></head><body><div class="card">\n<h2>拖两张记录表：带出批号/生产日期 + 出 CoA</h2>\n<div class="hint">作业单：__WORK__ · 两张各放各的框：左框放检测记录表（图一），右框放标识记录表（图二）。拖进去或点框选择。</div>\n<div class="slots">\n  <div class="slot" id="slot-lab" data-key="图一"><div class="label">图一 · 胶囊检测记录表</div><div class="tip">拖图片到这里 / 点我选文件</div><div class="fname"></div></div>\n  <div class="slot" id="slot-ident" data-key="图二"><div class="label">图二 · 标识管理记录表</div><div class="tip">拖图片到这里 / 点我选文件</div><div class="fname"></div></div>\n</div>\n<div class="bar"><button id="go" disabled>上传并执行</button><a href="__BACK__">返回作业单</a></div>\n<div id="msg"></div>\n</div>\n<script>\n(function(){\n  var ACTION = "__ACTION__";\n  var BACK = "__BACK__";\n  var files = {};\n  var go = document.getElementById("go");\n  var msg = document.getElementById("msg");\n  function slotEl(key){ return document.querySelector(".slot[data-key=\\"" + key + "\\"]"); }\n  function render(){\n    ["图一", "图二"].forEach(function(k){\n      var el = slotEl(k);\n      var f = files[k];\n      el.classList.toggle("done", !!f);\n      el.querySelector(".fname").textContent = f ? (f.name + " (" + Math.max(1, Math.round(f.size/1024)) + " KB)") : "";\n      el.querySelector(".tip").textContent = f ? "已就绪，可点此重选" : "拖图片到这里 / 点我选文件";\n    });\n    go.disabled = !(files["图一"] && files["图二"]);\n  }\n  ["图一", "图二"].forEach(function(key){\n    var el = slotEl(key);\n    el.addEventListener("click", function(){\n      var inp = document.createElement("input");\n      inp.type = "file"; inp.accept = "image/*";\n      inp.onchange = function(){ if (inp.files && inp.files[0]) { files[key] = inp.files[0]; render(); } };\n      inp.click();\n    });\n    ["dragenter","dragover"].forEach(function(t){ el.addEventListener(t, function(e){ e.preventDefault(); el.classList.add("over"); }); });\n    ["dragleave","drop"].forEach(function(t){ el.addEventListener(t, function(e){ e.preventDefault(); el.classList.remove("over"); }); });\n    el.addEventListener("drop", function(e){\n      var f = e.dataTransfer.files && e.dataTransfer.files[0];\n      if (f) { files[key] = f; render(); }\n    });\n  });\n  go.addEventListener("click", async function(){\n    go.disabled = true; msg.className = ""; msg.textContent = "正在识别两张记录表（OCR 要几十秒）…";\n    try {\n      var fd = new FormData();\n      fd.append("lab", files["图一"]); fd.append("ident", files["图二"]);\n      var res = await fetch(ACTION, { method:"POST", body: fd, credentials:"same-origin" });\n      var data = await res.json().catch(function(){ return {}; });\n      if (data.ok) {\n        msg.className = "ok"; msg.textContent = "CoA 已生成，正在回作业单…";\n        setTimeout(function(){ window.location.href = BACK; }, 1200);\n      } else {\n        msg.className = "err";\n        msg.textContent = "失败：" + ((data.error && (data.error.message || (data.error.data && data.error.data.message))) || res.status);\n        go.disabled = false;\n      }\n    } catch (err) { msg.className = "err"; msg.textContent = "网络错误：" + err; go.disabled = false; }\n  });\n  render();\n})();\n</script></body></html>'


BASE_PAGE = '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>色素成分（基础料）</title><style>\nbody{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#f4f5f7;margin:0;padding:24px;color:#222}\n.card{max-width:1000px;margin:0 auto;background:#fff;border-radius:10px;box-shadow:0 2px 10px rgba(0,0,0,.08);padding:24px}\nh2{margin:0 0 4px;font-size:20px}.hint{color:#777;font-size:13px;margin-bottom:16px}\n.bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px}\nselect,input,button{font-size:13px}\nselect{padding:7px 10px;border:1px solid #ccd2da;border-radius:6px}\n#drop{border:2px dashed #a9b4c2;border-radius:10px;padding:18px;text-align:center;color:#5b6675;background:#fafbfc;cursor:pointer}\n#drop.over{border-color:#7c4dff;background:#f3efff}\ntable{width:100%;border-collapse:collapse;margin-top:14px}\nth,td{border-bottom:1px solid #e6eaef;padding:6px 4px;font-size:13px;text-align:left}\ntd input{width:100%;padding:6px;border:1px solid #dfe3e8;border-radius:5px}\ntd.n{width:40px;color:#8a94a3}\nbutton{padding:8px 14px;border:0;border-radius:6px;background:#7c4dff;color:#fff;cursor:pointer}\nbutton.sec{background:#eceff4;color:#2a3342}\nbutton:disabled{background:#c3c8d0;cursor:not-allowed}\n#msg{margin-top:12px;font-size:13px}.ok{color:#1a7f37}.err{color:#c62828}\na{color:#7c4dff;font-size:13px}\n</style></head><body><div class="card">\n<h2>① 色素成分（基础料）</h2>\n<div class="hint">作业单：__WORK__ · 一页搞定：拖图/粘贴识别 → 下表可直接改 → 补英文名/CAS → 保存。不用跳来跳去。</div>\n<div class="bar">\n  <label>写到哪一版</label><select id="market"><option value="customer">客户版</option><option value="customs">海关版</option></select>\n  <button type="button" class="sec" id="reload">重新读取已保存的</button>\n</div>\n<div id="drop">把色素成分的图或 xlsx 拖到这里（或点我选文件）；截图后也可以直接 Ctrl+V 粘贴<div id="fname" style="font-size:12px;color:#1a7f37;margin-top:6px"></div></div>\n<table><thead><tr><th class="n">#</th><th>主要成分</th><th>英文名称</th><th>CAS号</th><th>浓度%</th><th class="n">删</th></tr></thead><tbody id="rows"></tbody></table>\n<div class="bar" style="margin-top:12px">\n  <button type="button" class="sec" id="add">添加一行</button>\n  <button type="button" class="sec" id="enrich">补英文名 / CAS</button>\n  <button type="button" id="save">保存到这一版</button>\n  <span id="total" style="font-size:13px;color:#555"></span>\n  <a href="__BACK__" style="margin-left:auto">返回作业单</a>\n</div>\n<div id="msg"></div>\n</div>\n<script>\n(function(){\n  var WORK = __ID__;\n  var BASE = "/api/v1/docs/batches/" + WORK + "/base";\n  var msg = document.getElementById("msg");\n  var tbody = document.getElementById("rows");\n  var marketSel = document.getElementById("market");\n  var state = [];\n  function say(t, ok){ msg.className = ok === false ? "err" : (ok ? "ok" : ""); msg.textContent = t || ""; }\n  function num(v){ var n = parseFloat(String(v || "0").replace("%","")); return isNaN(n) ? 0 : n; }\n  function render(){\n    tbody.innerHTML = "";\n    state.forEach(function(r, i){\n      var tr = document.createElement("tr");\n      tr.innerHTML = "<td class=\\"n\\">" + (i + 1) + "</td>";\n      ["cn","en","cas","pct"].forEach(function(k){\n        var td = document.createElement("td");\n        var inp = document.createElement("input");\n        inp.value = r[k] || "";\n        inp.addEventListener("input", function(){ r[k] = inp.value; updateTotal(); });\n        td.appendChild(inp); tr.appendChild(td);\n      });\n      var td = document.createElement("td"); td.className = "n";\n      var del = document.createElement("button"); del.type = "button"; del.className = "sec"; del.textContent = "×";\n      del.addEventListener("click", function(){ state.splice(i, 1); render(); });\n      td.appendChild(del); tr.appendChild(td);\n      tbody.appendChild(tr);\n    });\n    updateTotal();\n  }\n  function updateTotal(){\n    var sum = state.reduce(function(a, r){ return a + num(r.pct); }, 0);\n    document.getElementById("total").textContent = "合计 " + sum.toFixed(3) + "%（" + state.length + " 行）";\n  }\n  function load(){\n    say("正在读取…");\n    fetch(BASE, { credentials:"same-origin" }).then(function(r){ return r.json(); }).then(function(d){\n      var list = (d.data && d.data.markets) || [];\n      var m = list.filter(function(x){ return x.market === marketSel.value; })[0];\n      var rows = (m && m.rows) || (m && m.template_rows) || [];\n      state = rows.map(function(r){ return {cn:r.cn||"", en:r.en||"", cas:r.cas||"", pct:String(r.pct||"")}; });\n      render();\n      say(m && m.saved ? "已读取已保存的 " + state.length + " 行" : "这一版还没保存，显示的是模板行（改了记得保存）", true);\n    }).catch(function(e){ say("读取失败：" + e, false); });\n  }\n  marketSel.addEventListener("change", load);\n  document.getElementById("reload").addEventListener("click", load);\n  document.getElementById("add").addEventListener("click", function(){ state.push({cn:"",en:"",cas:"",pct:""}); render(); });\n  function sendFile(file){\n    var isXlsx = /\\.(xlsx|xlsm|xls)$/i.test(file.name || "");\n    var url = BASE + (isXlsx ? "/excel" : "/ocr");\n    var fd = new FormData(); fd.append("file", file);\n    document.getElementById("fname").textContent = file.name;\n    say("正在识别 " + file.name + " …");\n    fetch(url, { method:"POST", body: fd, credentials:"same-origin" }).then(function(r){ return r.json(); }).then(function(d){\n      if (!d.ok) { say("识别失败：" + ((d.error && (d.error.message || (d.error.data && d.error.data.message))) || "未知错误"), false); return; }\n      var got = (d.data && d.data.rows) || [];\n      state = got.map(function(r){ return {cn:r.cn||"", en:r.en||"", cas:r.cas||"", pct:String(r.pct||"")}; });\n      render();\n      say((d.data && d.data.note) || ("认出 " + state.length + " 行，确认后点保存"), true);\n    }).catch(function(e){ say("识别失败：" + e, false); });\n  }\n  var drop = document.getElementById("drop");\n  drop.addEventListener("click", function(){\n    var inp = document.createElement("input"); inp.type = "file"; inp.accept = "image/*,.xlsx,.xls,.xlsm";\n    inp.onchange = function(){ if (inp.files && inp.files[0]) { sendFile(inp.files[0]); } }; inp.click();\n  });\n  ["dragenter","dragover"].forEach(function(t){ drop.addEventListener(t, function(e){ e.preventDefault(); drop.classList.add("over"); }); });\n  ["dragleave","drop"].forEach(function(t){ drop.addEventListener(t, function(e){ e.preventDefault(); drop.classList.remove("over"); }); });\n  drop.addEventListener("drop", function(e){ var f = e.dataTransfer.files && e.dataTransfer.files[0]; if (f) { sendFile(f); } });\n  document.addEventListener("paste", function(e){\n    var items = (e.clipboardData && e.clipboardData.items) || [];\n    for (var i = 0; i < items.length; i++) {\n      if (items[i].type && items[i].type.indexOf("image/") === 0) {\n        var f = items[i].getAsFile(); if (f) { sendFile(f); }\n      }\n    }\n  });\n  document.getElementById("enrich").addEventListener("click", function(){\n    if (!state.length) { say("先识别或添加几行", false); return; }\n    say("正在补英文名/CAS…");\n    fetch(BASE + "/enrich", { method:"POST", credentials:"same-origin",\n      headers: {"Content-Type": "application/json"},\n      body: JSON.stringify({rows: state}) }).then(function(r){ return r.json(); }).then(function(d){\n      if (!d.ok) { say("补全失败：" + ((d.error && (d.error.message || (d.error.data && d.error.data.message))) || "未知错误"), false); return; }\n      var got = (d.data && d.data.rows) || [];\n      state = got.map(function(r){ return {cn:r.cn||"", en:r.en||"", cas:r.cas||"", pct:String(r.pct||"")}; });\n      render(); say((d.data && d.data.note) || "补好了，检查一下再保存", true);\n    }).catch(function(e){ say("补全失败：" + e, false); });\n  });\n  document.getElementById("save").addEventListener("click", function(){\n    say("正在保存…");\n    fetch(BASE, { method:"POST", credentials:"same-origin",\n      headers: {"Content-Type": "application/json"},\n      body: JSON.stringify({market: marketSel.value, rows: state, source: "manual"}) }).then(function(r){ return r.json(); }).then(function(d){\n      if (!d.ok) { say("保存失败：" + ((d.error && (d.error.message || (d.error.data && d.error.data.message))) || "未知错误"), false); return; }\n      say("已保存 " + state.length + " 行到" + (marketSel.value === "customer" ? "客户版" : "海关版"), true);\n    }).catch(function(e){ say("保存失败：" + e, false); });\n  });\n  load();\n})();\n</script></body></html>'


BATCH_PAGE = '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>批次作业查询</title><style>\nbody{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#f4f5f7;margin:0;padding:24px;color:#222}\n.card{max-width:1150px;margin:0 auto;background:#fff;border-radius:10px;box-shadow:0 2px 10px rgba(0,0,0,.08);padding:22px}\nh2{margin:0 0 12px}.bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:14px}\ninput,select{padding:8px 10px;border:1px solid #ccd2da;border-radius:6px;font-size:13px}\nbutton{padding:8px 16px;border:0;border-radius:6px;background:#7c4dff;color:#fff;cursor:pointer;font-size:13px}\na{color:#7c4dff;text-decoration:none}\ntable{width:100%;border-collapse:collapse}th,td{padding:8px 6px;border-bottom:1px solid #eef1f5;font-size:13px;text-align:left}\nth{color:#667;font-weight:600;background:#fafbfd}\n.tag{padding:2px 8px;border-radius:10px;font-size:12px}\n.draft{background:#eceff4;color:#5b6675}.running{background:#fff3cd;color:#8a6d00}.done{background:#e3f6e8;color:#1a7f37}.void{background:#fbe4e4;color:#b3261e}\n#count{color:#777;font-size:13px;margin-left:auto}\n</style></head><body><div class="card">\n<div style="display:flex;align-items:center;gap:14px;margin-bottom:10px">\n<h2 style="margin:0">批次作业查询</h2>\n<a href="/web#action=218&amp;model=qa.doc.batch&amp;view_type=list" style="margin-left:auto">← 返回批次作业</a>\n<a href="/web">Odoo 主界面</a>\n</div>\n<form class="bar" method="get" action="/qa/docs/batches">\n  <input name="q" value="__Q__" placeholder="作业单 / 批号 / 产品 / 商品名 / 香型" style="flex:1 1 260px">\n  <select name="state" onchange="this.form.submit()"><option value="">全部状态</option>__STATES__</select>\n  <select name="product_id" onchange="this.form.submit()"><option value="">全部产品</option>__PRODUCTS__</select>\n  <input type="date" name="date_from" value="__DATE_FROM__" onchange="this.form.submit()"> ~ <input type="date" name="date_to" value="__DATE_TO__" onchange="this.form.submit()">\n  <button type="submit">查询</button>\n  <a href="/qa/docs/batches">清空</a>\n  <span id="count">共 __COUNT__ 张</span>\n</form>\n<div class="bar" style="margin-top:-6px;color:#7b8594;font-size:12px">当前筛选：__FILTER_TXT__（改下拉/日期会立刻重新查询）</div>\n<table><thead><tr><th>作业单</th><th>产品</th><th>批号</th><th>生产日期</th><th>商品名</th><th>状态</th><th>产物</th></tr></thead><tbody>\n__ROWS__\n</tbody></table>\n</div></body></html>'
HELP_PAGE = '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>品管资料 · 使用说明</title><style>\nbody{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#f4f5f7;margin:0;padding:24px;color:#222;line-height:1.7}\n.card{max-width:880px;margin:0 auto;background:#fff;border-radius:10px;box-shadow:0 2px 10px rgba(0,0,0,.08);padding:26px}\nh2{margin:0 0 6px} h3{margin:18px 0 6px;font-size:15px}\n.hint{color:#777;font-size:13px}\nol,ul{margin:6px 0 6px 22px;padding:0} li{margin:6px 0;font-size:14px}\ncode{background:#f1f3f6;padding:1px 5px;border-radius:4px;font-size:13px}\n.tip{background:#f6f2ff;border-left:3px solid #7c4dff;padding:10px 12px;border-radius:6px;font-size:13px;margin:10px 0}\na{color:#7c4dff}\n</style></head><body><div class="card">\n<h2>品管资料 · 使用说明</h2>\n<div class="hint">资料模块 → 批次作业 → 打开/新建作业单，按下面 ①→⑤ 走。所有按钮都在作业单表头。</div>\n<h3>① 成分表 / 记录表（一个入口，三件事）</h3>\n<ol>\n<li>点表头 <b>「① 成分表 / 记录表」</b> → 页面顶部填 <b>香精编号</b>（必填，自动带出已有值）。</li>\n<li>把 <b>成分表 xlsx</b> 拖到第一张卡片 → 导入配方（可勾「只预览」先看再落库）。</li>\n<li>把 <b>图一 检测记录表</b>、<b>图二 标识记录表</b> 拖进记录表卡片的两个框；两张齐了会自动出 CoA 并回作业单。</li>\n</ol>\n<div class="tip">导入成分表时若提示「有多套配方」，在顶部香精编号填对后再拖一次即可（填产品编号 HU-xxxx 也认）。</div>\n<h3>① 色素成分（基础料）</h3>\n<ol>\n<li>点表头 <b>「① 色素成分（基础料）」</b> → 一页里：拖图 / Ctrl+V 粘贴 / 拖 xlsx → 识别结果直接进表格。</li>\n<li>表格里可直接改（主要成分 / 英文名 / CAS / 浓度%），可加行删行。</li>\n<li>点「补英文名 / CAS」自动补；点「保存到这一版」写入客户版或海关版。</li>\n</ol>\n<h3>① 成分核对 → ② PCT → ③ MSDS → ④ CoA → ⑤ TDS</h3>\n<ol>\n<li><b>① 成分核对</b>：跑客户版/海关版，跑完自动打开逐行结论（禁用/疑似/不在名单）。</li>\n<li><b>② 出 PCT</b>：需要先有色素成分；出完自动列产物，可「查看/下载」。</li>\n<li><b>③ 填 MSDS 第9部分</b>：独立页填密度/溶解度/外观/pH/单粒重/制表人/日期（外观、制表人可写中文，英文版自动英文化）→ <b>③ 出 MSDS</b>。</li>\n<li><b>④ 查看/审核 CoA</b>：看 CoA 文档、两张原图、下载 docx；「印上去的值」可直接改后存下重出。</li>\n<li><b>⑤ 出 TDS</b>：以 CoA 为底稿出 TDS（客户版/海关版）。</li>\n</ol>\n<h3>通用</h3>\n<ul>\n<li>表头 <b>「查看核对明细」「查看产物文件」</b> 随时回看；产物每行有「查看/下载」。</li>\n<li><b>定论 / 打印作业单（PDF）/ 作废</b> 在表头右侧。</li>\n<li>页面顶部黑色/红色提示条是操作结果，失败会写原因。</li>\n</ul>\n<div class="hint" style="margin-top:16px">文档版本 20.0.1.147.0 · 有问题把页面红字或截图发给维护人</div>\n</div></body></html>'


MSDS_PAGE = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>MSDS 第9部分</title><style>
body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;background:#f4f5f7;margin:0;padding:24px;color:#222}
.card{max-width:720px;margin:0 auto;background:#fff;border-radius:10px;box-shadow:0 2px 10px rgba(0,0,0,.08);padding:24px}
h2{margin:0 0 4px}.hint{color:#777;font-size:13px;margin-bottom:18px}
.row{display:flex;align-items:center;gap:12px;margin:12px 0}
.row label{width:200px;font-size:13px;color:#555}
.row input{flex:1;padding:9px;border:1px solid #ccd2da;border-radius:6px;font-size:14px}
button{padding:10px 20px;border:0;border-radius:6px;background:#7c4dff;color:#fff;font-size:14px;cursor:pointer}
a{color:#7c4dff;font-size:13px;margin-left:12px}
</style></head><body><div class="card">
<h2>MSDS 第9部分 · 理化特性</h2>
<div class="hint">作业单 __WORK__ · 只填数字/文字，单位不用写；填好点「存下」，回作业单出 MSDS 时就用这些值。</div>
<form method="post">
<input type="hidden" name="csrf_token" value="__CSRF__">
__ROWS__
<div style="margin-top:18px"><button type="submit">存下</button><a href="__BACK__">返回作业单</a></div>
</form></div></body></html>"""


PAGE_TEMPLATE = '<!DOCTYPE html>\n<html lang="zh-CN"><head><meta charset="utf-8"><title>__TITLE__</title>\n<style>\n body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#f4f5f7;margin:0;padding:24px;color:#222}\n .card{max-width:780px;margin:0 auto;background:#fff;border-radius:10px;box-shadow:0 2px 10px rgba(0,0,0,.08);padding:24px}\n h2{margin:0 0 4px;font-size:20px}\n .hint{color:#777;font-size:13px;margin-bottom:18px}\n .drop{border:2px dashed #a9b4c2;border-radius:12px;padding:36px 16px;text-align:center;color:#5b6675;cursor:pointer;transition:.15s;background:#fafbfc}\n .drop.over{border-color:#7c4dff;background:#f3efff;color:#4a2bb8}\n .drop.ready{border-style:solid;border-color:#2e9e5b;background:#f2fbf5}\n .drop .big{font-size:15px;margin-bottom:6px}\n .drop .sub{font-size:12px;color:#8a94a3}\n .drop b{color:#7c4dff}\n .drop.ready b{color:#2e9e5b}\n .files{margin:16px 0 4px;text-align:left}\n .file{display:flex;align-items:center;gap:10px;background:#fff;border:1px solid #dfe3e8;border-radius:8px;padding:10px 12px;margin:6px 0;box-shadow:0 1px 2px rgba(0,0,0,.04)}\n .file .slot{flex:0 0 64px;font-size:12px;color:#667;background:#eef1f5;border-radius:4px;text-align:center;padding:3px 0}\n .file .name{flex:1;font-size:13px;font-weight:600;color:#24303f;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}\n .file .size{font-size:12px;color:#8a94a3}\n .file .ok{color:#2e9e5b;font-weight:700}\n .file .rm{cursor:pointer;color:#b6bdc7;font-size:16px;line-height:1;padding:0 2px}\n .file .rm:hover{color:#c62828}\n .row{display:flex;align-items:center;gap:10px;margin:12px 0}\n .row label{width:150px;font-size:13px;color:#555}\n .row input[type=text],.row input[type=date]{flex:1;padding:8px;border:1px solid #ccd2da;border-radius:6px}\n .bar{display:flex;align-items:center;gap:12px;margin-top:18px}\n button{padding:10px 20px;border:0;border-radius:6px;background:#7c4dff;color:#fff;font-size:14px;cursor:pointer}\n button:disabled{background:#c3c8d0;cursor:not-allowed}\n a{color:#7c4dff;font-size:13px}\n .msg{margin-top:14px;font-size:13px}\n .ok{color:#1a7f37}.err{color:#c62828}\n</style></head>\n<body><div class="card">\n<h2>__TITLE__</h2>\n<div class="hint">作业单：__WORK__ · 把文件拖到下面虚线框，或点框选文件；拖入成功会显示绿色卡片，确认后点「上传并执行」。</div>\n<div id="drop" class="drop">\n  <div class="big" id="dropTitle">把文件拖到这里\u3000<b>（或点我选文件）</b></div>\n  <div class="sub" id="dropSub">支持拖拽，也可以点击选择</div>\n  <div id="picked" class="files"></div>\n</div>\n__FIELDS__\n<div class="bar"><button id="go" disabled>上传并执行</button><a href="__BACK__">返回作业单</a></div>\n<div id="msg" class="msg"></div>\n</div>\n<script>\n(function(){\n  const KIND = "__KIND__";\n  const ACTION = "__ACTION__";\n  const BACK = "__BACK__";\n  const drop = document.getElementById("drop");\n  const picked = document.getElementById("picked");\n  const dropTitle = document.getElementById("dropTitle");\n  const dropSub = document.getElementById("dropSub");\n  const go = document.getElementById("go");\n  const msg = document.getElementById("msg");\n  const SLOTS = KIND === "coa" ? ["图一","图二"] : ["成分表"];\n  let files = {};\n  function sizeText(n){ return n >= 1048576 ? (n/1048576).toFixed(1) + " MB" : Math.round(n/1024) + " KB"; }\n  function render(){\n    picked.innerHTML = "";\n    SLOTS.forEach(function(slot){\n      var f = files[slot];\n      if (!f) { return; }\n      var row = document.createElement("div");\n      row.className = "file";\n      row.innerHTML = "<span class=\\"slot\\">" + slot + "</span>" +\n        "<span class=\\"name\\">" + f.name + "</span>" +\n        "<span class=\\"size\\">" + sizeText(f.size) + "</span>" +\n        "<span class=\\"ok\\">✓</span>" +\n        "<span class=\\"rm\\" title=\\"移除\\">×</span>";\n      row.querySelector(".rm").addEventListener("click", function(ev){\n        ev.stopPropagation(); delete files[slot]; render();\n      });\n      picked.appendChild(row);\n    });\n    var count = Object.keys(files).length;\n    var ready = SLOTS.every(function(s){ return !!files[s]; });\n    drop.classList.toggle("ready", ready);\n    if (ready){\n      dropTitle.innerHTML = "<b>已就绪</b>\u3000把剩下的文件再拖进来也可以替换";\n      dropSub.textContent = "已选 " + count + " 个文件，点下面「上传并执行」";\n    } else {\n      dropTitle.innerHTML = "把文件拖到这里\u3000<b>（或点我选文件）</b>";\n      dropSub.textContent = count ? ("已选 " + count + " 个，还差 " + (SLOTS.length - count) + " 个") : "支持拖拽，也可以点击选择";\n    }\n    go.disabled = !ready;\n  }\n  function accept(fileList){\n    for (var i = 0; i < fileList.length; i++){\n      var f = fileList[i];\n      var slot = null;\n      if (KIND === "coa"){\n        slot = !files["图一"] ? "图一" : (!files["图二"] ? "图二" : "图一");\n      } else { slot = "成分表"; }\n      files[slot] = f;\n    }\n    render();\n  }\n  drop.addEventListener("click", function(){\n    var inp = document.createElement("input");\n    inp.type = "file"; inp.multiple = (KIND === "coa" || KIND === "base");\n    inp.accept = (KIND === "coa" || KIND === "base") ? "image/*,.xlsx,.xls,.xlsm" : ".xlsx,.xls";\n    inp.onchange = function(){ accept(inp.files); };\n    inp.click();\n  });\n  ["dragenter","dragover"].forEach(function(t){ drop.addEventListener(t, function(e){ e.preventDefault(); drop.classList.add("over"); }); });\n  ["dragleave","drop"].forEach(function(t){ drop.addEventListener(t, function(e){ e.preventDefault(); drop.classList.remove("over"); }); });\n  drop.addEventListener("drop", function(e){ if (e.dataTransfer.files) accept(e.dataTransfer.files); });\n  if (KIND === "base") {\n    document.addEventListener("paste", function(ev) {\n      var items = (ev.clipboardData && ev.clipboardData.items) || [];\n      for (var i = 0; i < items.length; i++) {\n        if (items[i].type && items[i].type.indexOf("image/") === 0) {\n          var f = items[i].getAsFile();\n          if (f) { accept([f]); }\n        }\n      }\n    });\n  }\n  go.addEventListener("click", async function(){\n    go.disabled = true; msg.className = "msg"; msg.textContent = "正在上传并执行，稍等（OCR/解析几秒到一分钟）…";\n    try {\n      var fd = new FormData();\n      if (KIND === "coa"){ fd.append("lab", files["图一"]); fd.append("ident", files["图二"]); }\n      else {\n        fd.append("file", files["成分表"]); fd.append("apply", "1");\n        var code = document.getElementById("code"); if (code && code.value) fd.append("flavor_code", code.value);\n        var lot = document.getElementById("lot"); if (lot && lot.value) fd.append("lot_no", lot.value);\n        var dt = document.getElementById("date"); if (dt && dt.value) fd.append("production_date", dt.value);\n        var mk = document.getElementById("market"); if (mk) fd.append("market", mk.value);\n      }\n      var res = await fetch(ACTION, { method:"POST", body: fd, credentials:"same-origin", headers:{"X-Requested-With":"XMLHttpRequest"} });\n      var data = await res.json().catch(function(){ return {}; });\n      if (data.ok){\n        msg.className = "msg ok"; msg.textContent = "成功，正在返回作业单…";\n        setTimeout(function(){ window.location.href = BACK; }, 900);\n      } else {\n        var why = (data.error && (data.error.message\n                    || (data.error.data && data.error.data.message)\n                    || (data.error.data && data.error.data.name)))\n                  || ("HTTP " + res.status + "，服务器没给原因（看 Odoo 日志）");\n        msg.className = "msg err"; msg.textContent = "失败：" + why;\n        go.disabled = false;\n      }\n    } catch (err){ msg.className = "msg err"; msg.textContent = "网络错误：" + err; go.disabled = false; }\n  });\n  render();\n})();\n</script></body></html>'



def _attachment_bytes(att):
    """ir.attachment 的二进制内容：raw 可能是文件对象，统一读成 bytes。"""
    if not att:
        return b""
    try:
        raw = att.raw
    except Exception:
        return b""
    # Odoo 20：raw 是 LocalBinaryFile（BinaryValue），内容在 .content 上
    content = getattr(raw, "content", None)
    if content is not None:
        return content
    if hasattr(raw, "read"):
        return raw.read()
    return raw or b""


def _binary_content_bytes(value):
    if not value:
        return b""
    content = getattr(value, "content", None)
    if content is not None:
        return content
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    import base64 as _b64
    return _b64.b64decode(value)


def _response(payload, status=200):
    return request.make_response(
        json.dumps(payload, ensure_ascii=False, default=str),
        headers=[("Content-Type", "application/json; charset=utf-8")],
        status=status,
    )


def ok(data=None, status=200):
    return _response({"ok": True, "data": data}, status)


def err(message, code="bad_request", status=400):
    return _response({"ok": False, "error": {"code": code, "message": message}}, status)


def api(func):
    """统一异常 → JSON；避免把 Odoo 的 HTML 错误页丢给前端。"""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        # 《系统技术架构-v1》§9.2：不能「知道 URL 就能进」。JSON 接口只对资料组开放。
        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            return err("这个接口只对资料组开放。", "forbidden", 403)
        try:
            return ok(func(*args, **kwargs))
        except AccessError as exc:
            # 权限错误一定要落日志：只回给前端一句话，事后查不出是哪个模型
            _logger.warning("AccessError in %s: %s", func.__name__, exc)
            return err(str(exc) or "无权访问该数据", "access_denied", 403)
        except ValidationError as exc:
            return err(str(exc), "validation_error", 422)
        except UserError as exc:
            return err(str(exc), "rejected", 422)
        except ValueError as exc:
            return err(str(exc), "invalid_argument", 400)

    return wrapper


def body():
    raw = request.httprequest.get_data(cache=False, as_text=True) or ""
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        raise UserError("请求体不是合法 JSON。")
    if not isinstance(data, dict):
        raise UserError("请求体必须是 JSON 对象。")
    return data


def arg_int(name, default=None, source=None):
    raw = (source or request.httprequest.args).get(name)
    if raw in (None, ""):
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise UserError("参数 %s 必须是整数。" % name)


def paging(size):
    page = max(1, arg_int("page", 1) or 1)
    limit = arg_int("page_size", size) or size
    limit = max(1, min(limit, PAGE_SIZE_MAX))
    return page, limit, (page - 1) * limit


def m2o(rec):
    if not rec:
        return None
    r = rec.sudo()
    return {"id": r.id, "name": r.display_name}


def dt(value):
    return fields.Datetime.to_string(value) if value else None


def d(value):
    return fields.Date.to_string(value) if value else None


def selection(record, field_name):
    """取 Selection 的中文标签。"""
    field = record._fields.get(field_name)
    if not field or not isinstance(field, fields.Selection):
        return None
    value = record[field_name]
    return dict(field.selection).get(value, value) if value else None


def s(value):
    """Char 字段为空时 ORM 返回 False；统一成 None，前端才能显示占位符。"""
    if value is False or value is None:
        return None
    return value


def null_reason_pair(record):
    """缺失原因：'none' 等于有值，按空返回，避免前端把 none 当文案显示。"""
    value = record.null_reason if "null_reason" in record._fields else None
    if not value or value == "none":
        return None, None
    return value, selection(record, "null_reason")


def _user_payload():
    user = request.env.user
    can_issue = user.has_group("qa_docs.group_docs_manager") or user.has_group("base.group_system")
    return {
        "uid": user.id,
        "name": user.name,
        "login": user.login,
        "is_docs_user": user.has_group("qa_docs.group_docs_user"),
        "can_issue": can_issue,
        "is_admin": user.has_group("base.group_system"),
        "company": m2o(user.company_id),
    }


# --------------------------------------------------------------------------- #
# 序列化
# --------------------------------------------------------------------------- #
def ser_check(check):
    reason_code, reason_label = null_reason_pair(check)
    return {
        "id": check.id,
        "name": check.name,
        "object_kind": check.object_kind,
        "fact": m2o(check.fact_id),
        "measure_code": s(check.measure_code),
        "limit_min": check.limit_min,
        "limit_max": check.limit_max,
        "limit_text": s(check.limit_text),
        "measured_num": check.measured_num,
        "measured_text": s(check.measured_text),
        "unit": s(check.unit),
        "result": check.result,
        "result_label": selection(check, "result"),
        "null_reason": reason_code,
        "null_reason_label": reason_label,
        "reason": s(check.reason),
        "source_version": s(check.source_version),
        "limit_checksum": s(check.limit_checksum),
        "approval_state": check.approval_state,
        "approval_state_label": selection(check, "approval_state"),
        "checked_at": dt(check.checked_at),
    }


def ser_document(doc, with_checks=False):
    checks = doc.check_ids
    data = {
        "id": doc.id,
        "name": s(doc.name),
        "doc_type": doc.doc_type,
        "doc_type_label": selection(doc, "doc_type"),
        "variant": doc.variant,
        "variant_label": selection(doc, "variant"),
        "state": doc.state,
        "state_label": selection(doc, "state"),
        "revision": doc.revision,
        "product": m2o(doc.product_id),
        "batch": m2o(doc.batch_id),
        "entity_key": s(doc.entity_key),
        "template": m2o(doc.template_id),
        "issue_count": doc.issue_count,
        "first_issued_on": d(doc.first_issued_on),
        "issued_on": d(doc.issued_on),
        "expiry": d(doc.expiry),
        "signer_name": s(doc.signer_name),
        "signed_at": dt(doc.signed_at),
        "sign_note": s(doc.sign_note),
        "verify_state": doc.verify_state,
        "verify_state_label": selection(doc, "verify_state"),
        "supersedes": m2o(doc.supersedes_id),
        "check_total": len(checks),
        "check_fail": len(checks.filtered(lambda c: c.result == "fail")),
        "check_pending": len(checks.filtered(lambda c: c.result == "pending")),
        "note": s(doc.note),
        "updated": dt(doc.write_date),
    }
    if with_checks:
        data["checks"] = [ser_check(c) for c in checks]
    return data


def ser_summary(row):
    return {
        "document_id": row.document_id.id if row.document_id else None,
        "document_name": row.document_name,
        "product": m2o(row.product_id),
        "batch": m2o(row.batch_id),
        "variant": row.variant,
        "state": row.state,
        "total_count": row.total_count,
        "tested_count": row.tested_count,
        "pass_count": row.pass_count,
        "fail_count": row.fail_count,
        "pending_count": row.pending_count,
        "na_count": row.na_count,
        "pending_items": s(row.pending_items),
        "pending_reasons": s(row.pending_reasons),
        "summary_text": s(row.summary_text),
    }


def ser_fact(fact):
    reason_code, reason_label = null_reason_pair(fact)
    return {
        "id": fact.id,
        "fact_no": s(fact.fact_no),
        "source_fact_no": s(fact.source_fact_no),
        "entity_type": fact.entity_type,
        "entity_type_label": selection(fact, "entity_type"),
        "entity_key": s(fact.entity_key),
        "field_code": s(fact.field_code),
        "value_text": s(fact.value_text),
        "value_num": fact.value_num,
        "unit": s(fact.unit),
        "raw_text": s(fact.raw_text),
        "variant": fact.variant,
        "variant_label": selection(fact, "variant"),
        "null_reason": reason_code,
        "null_reason_label": reason_label,
        "state": fact.state,
        "state_label": selection(fact, "state"),
        "product": m2o(fact.product_id),
        "batch": m2o(fact.batch_id),
        "formula": m2o(fact.formula_id),
        "source": m2o(fact.source_id),
        "confirmed_by": m2o(fact.confirmed_by),
        "confirmed_at": dt(fact.confirmed_at),
        "note": s(fact.note),
    }


# --------------------------------------------------------------------------- #
# 接口
# --------------------------------------------------------------------------- #
class QaDocsApi(http.Controller):
    # ---- 用户与元数据 ---------------------------------------------------- #
    @http.route(API + "/me", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def me(self, **kw):
        return _user_payload()

    @http.route(API + "/meta", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def meta(self, **kw):
        Doc = request.env["qa.doc.document"]
        Check = request.env["qa.doc.check"]
        Fact = request.env["qa.doc.fact"]
        Field = request.env["qa.doc.field"]
        return {
            "doc_type": [{"value": k, "label": v} for k, v in Doc._fields["doc_type"].selection],
            "variant": [{"value": k, "label": v} for k, v in Doc._fields["variant"].selection],
            "state": [{"value": k, "label": v} for k, v in Doc._fields["state"].selection],
            "check_result": [{"value": k, "label": v} for k, v in Check._fields["result"].selection],
            "fact_state": [{"value": k, "label": v} for k, v in Fact._fields["state"].selection],
            "entity_type": [{"value": k, "label": v} for k, v in Fact._fields["entity_type"].selection],
            "null_reason": [{"value": k, "label": v} for k, v in Fact._fields["null_reason"].selection],
            "data_type": [{"value": k, "label": v} for k, v in Field._fields["data_type"].selection],
            "products": request.env["product.product"].sudo().search_read([], ["id", "name", "default_code"], limit=500),
            "batches": request.env["qa.batch"].sudo().search_read([], ["id", "name"], limit=500),
        }

    # ---- 工作台 ---------------------------------------------------------- #
    @http.route(API + "/dashboard", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def dashboard(self, **kw):
        Doc = request.env["qa.doc.document"]
        Check = request.env["qa.doc.check"]
        Fact = request.env["qa.doc.fact"]
        Summary = request.env["qa.doc.check.summary"]
        Banlist = request.env["qa.doc.banlist"]
        Line = request.env["qa.doc.banlist.line"]
        Work = request.env["qa.doc.batch"]
        Artifact = request.env["qa.doc.batch.artifact"]
        pending_rows = Summary.search([("pending_count", ">", 0)], order="pending_count desc", limit=5)
        works = Work.search([("active", "=", True)])
        todo_works = works.filtered(
            lambda w: w.state != "void"
            and any(s.state not in ("done", "skip") for s in w.step_ids)
        )
        return {
            "batches": {
                "total": len(works),
                "running": len(works.filtered(lambda w: w.state == "running")),
                "done": len(works.filtered(lambda w: w.state == "done")),
                "void": len(works.filtered(lambda w: w.state == "void")),
                "artifacts": Artifact.search_count([]),
                "todo": len(todo_works),
                "recent": [
                    {
                        "id": w.id, "name": s(w.name), "state": w.state,
                        "state_label": selection(w, "state"),
                        "product": m2o(w.product_id), "lot_no": s(w.lot_no),
                        "step_done": w.step_done_count, "step_total": w.step_total,
                        "artifact_count": w.artifact_count,
                    }
                    for w in works.sorted(lambda r: r.id, reverse=True)[:6]
                ],
            },
            "documents": {
                "total": Doc.search_count([]),
                "draft": Doc.search_count([("state", "=", "draft")]),
                "issued": Doc.search_count([("state", "=", "issued")]),
                "void": Doc.search_count([("state", "=", "void")]),
            },
            "checks": {
                "total": Check.search_count([]),
                "pending": Check.search_count([("result", "=", "pending")]),
                "fail": Check.search_count([("result", "=", "fail")]),
            },
            "facts": {
                "total": Fact.search_count([]),
                "pending": Fact.search_count([("state", "=", "pending")]),
                "confirmed": Fact.search_count([("state", "=", "confirmed")]),
            },
            "banlists": {
                "versions": Banlist.search_count([("active", "=", True)]),
                "lines": Line.search_count([("active", "=", True)]),
            },
            "pending_documents": [ser_summary(r) for r in pending_rows],
            "recent_documents": [ser_document(r) for r in Doc.search([], order="id desc", limit=5)],
        }

    # ---- 文档 ------------------------------------------------------------ #
    @http.route(API + "/documents", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def documents(self, **kw):
        Doc = request.env["qa.doc.document"]
        args = request.httprequest.args
        domain = []
        for key in ("state", "doc_type", "variant"):
            value = args.get(key)
            if value:
                domain.append((key, "=", value))
        for key in ("product_id", "batch_id"):
            value = arg_int(key, source=args)
            if value:
                domain.append((key, "=", value))
        q = (args.get("q") or "").strip()
        if q:
            domain += ["|", "|", ("name", "ilike", q), ("entity_key", "ilike", q), ("signer_name", "ilike", q)]
        page, limit, offset = paging(20)
        total = Doc.search_count(domain)
        records = Doc.search(domain, order="id desc", limit=limit, offset=offset)
        return {"total": total, "page": page, "page_size": limit, "items": [ser_document(r) for r in records]}

    @http.route(API + "/documents/<int:doc_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def document_detail(self, doc_id, **kw):
        Doc = request.env["qa.doc.document"]
        doc = Doc.browse(doc_id).exists()
        if not doc:
            raise UserError("文档不存在或已删除。")
        chain = Doc.search(
            [
                ("product_id", "=", doc.product_id.id),
                ("batch_id", "=", doc.batch_id.id),
                ("doc_type", "=", doc.doc_type),
                ("variant", "=", doc.variant),
            ],
            order="revision desc",
        )
        summary = request.env["qa.doc.check.summary"].search([("document_id", "=", doc.id)], limit=1)
        data = ser_document(doc, with_checks=True)
        data["summary"] = ser_summary(summary) if summary else None
        data["chain"] = [
            {"id": r.id, "name": r.name, "revision": r.revision, "state": r.state, "signed_at": dt(r.signed_at)}
            for r in chain
        ]
        data["runs"] = [
            {
                "id": run.id,
                "rule_version": run.rule_version,
                "run_at": dt(run.run_at),
                "output_text": run.output_text,
                "inputs": run.inputs,
            }
            for run in doc.run_ids
        ]
        return data

    @http.route(API + "/documents/<int:doc_id>/issue", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def document_issue(self, doc_id, **kw):
        doc = request.env["qa.doc.document"].browse(doc_id).exists()
        if not doc:
            raise UserError("文档不存在或已删除。")
        payload = body()
        vals = {}
        if payload.get("signer_id"):
            vals["signer_id"] = int(payload["signer_id"])
        if payload.get("signer_name"):
            vals["signer_name"] = payload["signer_name"]
        if payload.get("sign_note"):
            vals["sign_note"] = payload["sign_note"]
        if payload.get("issued_on"):
            vals["issued_on"] = fields.Date.to_date(payload["issued_on"])
        if vals:
            doc.write(vals)
        doc.action_issue()
        return ser_document(doc)

    @http.route(API + "/documents/<int:doc_id>/reissue", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def document_reissue(self, doc_id, **kw):
        doc = request.env["qa.doc.document"].browse(doc_id).exists()
        if not doc:
            raise UserError("文档不存在或已删除。")
        action = doc.action_reissue()
        new = request.env["qa.doc.document"].browse(action["res_id"])
        return {"new_document": ser_document(new), "source_document": ser_document(doc)}

    @http.route(API + "/documents/<int:doc_id>/void", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def document_void(self, doc_id, **kw):
        doc = request.env["qa.doc.document"].browse(doc_id).exists()
        if not doc:
            raise UserError("文档不存在或已删除。")
        doc.action_void(body().get("reason"))
        return ser_document(doc)

    # ---- 待核汇总 -------------------------------------------------------- #
    @http.route(API + "/check-summary", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def check_summary(self, **kw):
        Summary = request.env["qa.doc.check.summary"]
        domain = []
        if request.httprequest.args.get("only_pending") in ("1", "true", "yes"):
            domain.append(("pending_count", ">", 0))
        page, limit, offset = paging(50)
        total = Summary.search_count(domain)
        rows = Summary.search(domain, order="pending_count desc, document_id desc", limit=limit, offset=offset)
        return {"total": total, "page": page, "page_size": limit, "items": [ser_summary(r) for r in rows]}

    @http.route(API + "/work-todos", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def work_todos(self, **kw):
        """「待核汇总」的批次部分：还没走完五步的作业单 + 缺哪几步/缺哪些产物。"""
        Work = request.env["qa.doc.batch"]
        args = request.httprequest.args
        items, total = [], 0
        for work in Work.search([("active", "=", True), ("state", "!=", "void")], order="id desc"):
            todo = work.step_ids.filtered(lambda s: s.state not in ("done", "skip"))
            if not todo and work.state == "done":
                continue
            total += 1
            if len(items) >= 60:
                continue
            items.append({
                "id": work.id, "name": s(work.name), "state": work.state,
                "state_label": selection(work, "state"),
                "product": m2o(work.product_id), "lot_no": s(work.lot_no),
                "step_done": work.step_done_count, "step_total": work.step_total,
                "outstanding": [
                    {"code": st.code, "label": selection(st, "code"), "state": st.state,
                     "state_label": selection(st, "state")}
                    for st in todo.sorted(lambda r: r.seq)
                ],
                "artifact_count": work.artifact_count,
                "facts_pending": request.env["qa.doc.fact"].search_count([
                    ("entity_key", "=", s(work.name)), ("state", "=", "pending"),
                ]) if work.name else 0,
                "updated_at": work.write_date and fields.Datetime.to_string(work.write_date) or "",
            })
        return {"total": total, "items": items}

    # ---- 字段注册 -------------------------------------------------------- #
    @http.route(API + "/fields", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def fields_registry(self, **kw):
        Field = request.env["qa.doc.field"]
        args = request.httprequest.args
        domain = [("active", "=", True)]
        if args.get("entity_scope"):
            domain.append(("entity_scope", "=", args["entity_scope"]))
        if args.get("state"):
            domain.append(("state", "=", args["state"]))
        q = (args.get("q") or "").strip()
        if q:
            domain += ["|", "|", ("code", "ilike", q), ("name", "ilike", q), ("owner", "ilike", q)]
        page, limit, offset = paging(200)
        total = Field.search_count(domain)
        rows = Field.search(domain, order="sequence, code", limit=limit, offset=offset)
        return {
            "total": total,
            "page": page,
            "page_size": limit,
            "items": [
                {
                    "id": r.id,
                    "code": s(r.code),
                    "name": s(r.name),
                    "data_type": r.data_type,
                    "data_type_label": selection(r, "data_type"),
                    "unit": s(r.unit),
                    "enum_values": s(r.enum_values),
                    "entity_scope": r.entity_scope,
                    "required": r.required,
                    "owner": s(r.owner),
                    "state": r.state,
                    "effective_version": s(r.effective_version),
                    "source_ref": s(r.source_ref),
                    "note": s(r.note),
                }
                for r in rows
            ],
        }

    # ---- 事实 ------------------------------------------------------------ #
    @http.route(API + "/facts", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def facts(self, **kw):
        Fact = request.env["qa.doc.fact"]
        args = request.httprequest.args
        domain = []
        for key in ("entity_type", "entity_key", "field_code", "state", "variant", "null_reason"):
            value = args.get(key)
            if value:
                domain.append((key, "=", value))
        for key in ("product_id", "batch_id", "formula_id", "source_id"):
            value = arg_int(key, source=args)
            if value:
                domain.append((key, "=", value))
        q = (args.get("q") or "").strip()
        if q:
            domain += ["|", "|", "|", ("fact_no", "ilike", q), ("field_code", "ilike", q), ("raw_text", "ilike", q), ("entity_key", "ilike", q)]
        page, limit, offset = paging(50)
        total = Fact.search_count(domain)
        rows = Fact.search(domain, order="id desc", limit=limit, offset=offset)
        return {"total": total, "page": page, "page_size": limit, "items": [ser_fact(r) for r in rows]}

    @http.route(API + "/facts", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def fact_create(self, **kw):
        payload = body()
        missing = [k for k in ("entity_type", "entity_key", "field_code") if not payload.get(k)]
        if missing:
            raise UserError("缺少必填项：%s" % ", ".join(missing))
        Field = request.env["qa.doc.field"]
        field = Field.search([("code", "=", payload["field_code"]), ("active", "=", True)], limit=1)
        if not field:
            raise UserError("字段编码 %s 未在字段注册表中登记。" % payload["field_code"])
        vals = {
            "entity_type": payload["entity_type"],
            "entity_key": payload["entity_key"],
            "field_code": payload["field_code"],
            "variant": payload.get("variant") or "none",
            "unit": payload.get("unit") or field.unit or False,
            "raw_text": payload.get("raw_text") or False,
            "note": payload.get("note") or False,
            "null_reason": payload.get("null_reason") or "none",
            "state": payload.get("state") or "pending",
            "source_fact_no": payload.get("source_fact_no") or False,
        }
        if vals["state"] == "confirmed":
            vals["confirmed_by"] = request.env.uid
            vals["confirmed_at"] = fields.Datetime.now()
        if field.data_type in ("number", "integer"):
            if payload.get("value_num") in (None, ""):
                if vals["null_reason"] == "none":
                    raise UserError("数值型字段必须填数值，或选择缺失原因。")
            else:
                vals["value_num"] = float(payload["value_num"])
        else:
            vals["value_text"] = payload.get("value_text") or ""
        for key in ("product_id", "batch_id", "formula_id", "source_id"):
            if payload.get(key):
                vals[key] = int(payload[key])
        fact = request.env["qa.doc.fact"].create(vals)
        return ser_fact(fact)

    @http.route(API + "/facts/<int:fact_id>/void", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def fact_void(self, fact_id, **kw):
        fact = request.env["qa.doc.fact"].browse(fact_id).exists()
        if not fact:
            raise UserError("事实不存在或已删除。")
        fact.write({"state": "void", "note": body().get("reason") or fact.note})
        return ser_fact(fact)

    # ---- 禁用清单 -------------------------------------------------------- #
    @http.route(API + "/banlists", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def banlists(self, **kw):
        Line = request.env["qa.doc.banlist.line"]
        rows = request.env["qa.doc.banlist"].search([("active", "=", True)], order="list_code, version_label desc")
        return {
            "total": len(rows),
            "items": [
                {
                    "id": r.id,
                    "name": s(r.name),
                    "list_code": s(r.list_code),
                    "version_label": s(r.version_label),
                    "effective_from": d(r.effective_from),
                    "file_sha256": s(r.file_sha256),
                    "state": r.state,
                    "state_label": selection(r, "state"),
                    "line_count": r.line_count,
                    "name_count": Line.search_count([("banlist_id", "=", r.id), ("name_cn", "!=", False)]),
                    "cas_count": Line.search_count([("banlist_id", "=", r.id), ("cas_no", "!=", False)]),
                    "source": m2o(r.source_id),
                    "note": s(r.note),
                }
                for r in rows
            ],
        }

    @http.route(API + "/banlists/import", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def banlist_import(self, **kw):
        """导入一份新的禁用清单版本（xlsx）：登记素材 + 建版本 + 逐行入库。

        表头按关键词认：CAS / 中文 / 英文 / 说明（没有 CAS 就只按名称匹配）。
        """
        from openpyxl import load_workbook

        form = request.httprequest.form
        name = (form.get("name") or "").strip()
        list_code = (form.get("list_code") or "").strip().upper()
        version = (form.get("version_label") or "").strip()
        eff = (form.get("effective_from") or "").strip() or False
        if not (name and list_code and version):
            raise UserError("清单名称、清单代码（如 CN / EU）、版本 都要填。")
        path, file_name = self._save_upload(exts=(".xlsx", ".xlsm"))
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
            sha = hashlib.sha256(raw).hexdigest()
            wb = load_workbook(path, read_only=True, data_only=True)
            ws = wb[wb.sheetnames[0]]
            header_row, cols = None, {}
            for idx, row in enumerate(ws.iter_rows(min_row=1, max_row=10, values_only=True), start=1):
                heads = [str(c or "").strip().lower() for c in row]
                if any("cas" in h for h in heads):
                    header_row = idx
                    for pos, head in enumerate(heads):
                        if "cas" in head:
                            cols["cas"] = pos
                        elif "中文" in head:
                            cols["cn"] = pos
                        elif "英文" in head:
                            cols["en"] = pos
                        elif "说明" in head or "原因" in head or "备注" in head:
                            cols["note"] = pos
                    break
            if not header_row:
                raise UserError("这份表里找不到带「CAS」的表头行，认不出列。")
            lines, seen = [], set()
            for idx, row in enumerate(ws.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1):
                cas_raw = str(row[cols["cas"]] or "").strip() if "cas" in cols else ""
                cn = str(row[cols["cn"]] or "").strip() if "cn" in cols else ""
                en = str(row[cols["en"]] or "").strip() if "en" in cols else ""
                note = str(row[cols["note"]] or "").strip() if "note" in cols else ""
                cas = request.env["qa.doc.banlist"].normalize_cas(cas_raw) or ""
                if not cas and not cn:
                    continue
                key = (cas, cn)
                if key in seen:
                    continue
                seen.add(key)
                lines.append({
                    "seq": len(lines) + 1, "cas_no": cas or False, "cas_raw": cas_raw or False,
                    "name_cn": cn or False, "name_en": en or False,
                    "reason": note or False,
                    "match_type": "both" if (cas and cn) else ("cas" if cas else "name"),
                    "source_row": idx,
                })
            if not lines:
                raise UserError("这份表里没读到有效条目（CAS 或中文名至少要有一列有内容）。")
            Source = request.env["qa.doc.source"]
            att = request.env["ir.attachment"].create({
                "name": file_name, "raw": raw,
                "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            })
            source = Source.create({
                "name": "%s（%s）" % (name, version), "kind": "xlsx_banlist",
                "attachment_id": att.id, "file_name": file_name,
                "file_sha256": sha, "file_size": len(raw),
                "version_label": version, "provider": "资料部",
            })
            Banlist = request.env["qa.doc.banlist"]
            existing = Banlist.search([("list_code", "=", list_code), ("version_label", "=", version)], limit=1)
            if existing:
                raise UserError("「%s / %s」这个版本已经导过了，别再导一遍。" % (list_code, version))
            rec = Banlist.create({
                "name": name, "list_code": list_code, "version_label": version,
                "effective_from": eff or False, "source_id": source.id,
                "note": "由「导入清单版本」上传",
            })
            rec.env["qa.doc.banlist.line"].create([dict(line, banlist_id=rec.id) for line in lines])
            return {"banlist": {
                "id": rec.id, "name": rec.name, "list_code": rec.list_code,
                "version_label": rec.version_label, "lines": len(lines),
                "effective_from": str(rec.effective_from or ""),
            }}
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    @http.route(API + "/banlists/<int:banlist_id>/lines", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def banlist_lines(self, banlist_id, **kw):
        Line = request.env["qa.doc.banlist.line"]
        args = request.httprequest.args
        domain = [("banlist_id", "=", banlist_id)]
        q = (args.get("q") or "").strip()
        if q:
            domain += ["|", "|", ("cas_no", "ilike", q), ("name_cn", "ilike", q), ("name_en", "ilike", q)]
        if args.get("match_type"):
            domain.append(("match_type", "=", args["match_type"]))
        if args.get("has_name") in ("1", "true", "True"):
            domain.append(("name_cn", "!=", False))
        page, limit, offset = paging(50)
        total = Line.search_count(domain)
        rows = Line.search(domain, order="seq", limit=limit, offset=offset)
        return {
            "total": total,
            "page": page,
            "page_size": limit,
            "items": [
                {
                    "id": r.id,
                    "seq": r.seq,
                    "cas_no": s(r.cas_no),
                    "cas_raw": s(r.cas_raw),
                    "name_cn": s(r.name_cn),
                    "name_en": s(r.name_en),
                    "reason": s(r.reason),
                    "match_type": s(r.match_type),
                    "source_row": s(r.source_row),
                }
                for r in rows
            ],
        }

    # ---- 配方成分与合规核对 ---------------------------------------------- #
    def _banlist_index(self):
        """把启用清单的全部条目建成 CAS / 中文名 / 英文名 三个索引，供成分逐个比对。"""
        Line = request.env["qa.doc.banlist.line"]
        rows = Line.search([("active", "=", True), ("banlist_id.state", "=", "active")])
        cas_index, cn_index, en_index, versions = {}, {}, {}, {}
        for r in rows:
            list_code = s(r.banlist_id.list_code)
            item = {
                "line_id": r.id,
                "list_code": list_code,
                "version_label": s(r.banlist_id.version_label),
                "seq": r.seq,
                "cas_no": s(r.cas_no),
                "cas_raw": s(r.cas_raw),
                "name_cn": s(r.name_cn),
                "name_en": s(r.name_en),
                "reason": s(r.reason),
            }
            if list_code and list_code not in versions:
                versions[list_code] = {
                    "list_code": list_code,
                    "version_label": item["version_label"],
                    "line_count": r.banlist_id.line_count,
                }
            if item["cas_no"]:
                cas_index.setdefault(item["cas_no"].strip(), []).append(item)
            if item["name_cn"]:
                cn_index.setdefault(item["name_cn"].strip(), []).append(item)
            if item["name_en"]:
                en_index.setdefault(item["name_en"].strip().lower(), []).append(item)
        return {"cas": cas_index, "cn": cn_index, "en": en_index, "versions": versions}

    @staticmethod
    def _match_ingredient(ing, index):
        """按 CAS → 中文名 → 英文名 精确比对，返回按清单行去重后的命中条目。"""
        found = {}
        cas = (ing.cas_no or "").strip()
        if cas:
            for item in index["cas"].get(cas, []):
                found[item["line_id"]] = dict(item, match_by="cas")
        name_cn = (ing.material_name_cn or "").strip()
        if name_cn:
            for item in index["cn"].get(name_cn, []):
                found.setdefault(item["line_id"], dict(item, match_by="name_cn"))
        name_en = (ing.material_name_en or "").strip().lower()
        if name_en:
            for item in index["en"].get(name_en, []):
                found.setdefault(item["line_id"], dict(item, match_by="name_en"))
        return list(found.values())

    @staticmethod
    def _verdict(hit_count, total_count):
        if not total_count:
            return "empty", "无成分"
        if hit_count:
            return "fail", "命中禁用物质"
        return "pass", "未见命中"

    @http.route(API + "/formulas", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def formulas(self, **kw):
        index = self._banlist_index()
        rows = request.env["qa.doc.formula"].search(
            [("active", "=", True)], order="product_id, variant, version desc"
        )
        items = []
        for f in rows:
            ings = f.ingredient_ids
            hit = sum(1 for i in ings if self._match_ingredient(i, index))
            total = len(ings)
            verdict, verdict_label = self._verdict(hit, total)
            items.append(
                {
                    "id": f.id,
                    "name": s(f.name),
                    "formula_type": f.formula_type,
                    "formula_type_label": selection(f, "formula_type"),
                    "product": m2o(f.product_id),
                    "flavor_code": s(f.flavor_code),
                    "variant": f.variant,
                    "variant_label": selection(f, "variant"),
                    "version": s(f.version),
                    "dosage_rate": f.dosage_rate,
                    "state": f.state,
                    "state_label": selection(f, "state"),
                    "effective_from": d(f.effective_from),
                    "line_count": total,
                    "cas_count": sum(1 for i in ings if (i.cas_no or "").strip()),
                    "hit_count": hit,
                    "verdict": verdict,
                    "verdict_label": verdict_label,
                }
            )
        return {
            "total": len(items),
            "items": items,
            "banlists": list(index["versions"].values()),
        }

    @http.route(API + "/formulas/<int:formula_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def formula_detail(self, formula_id, **kw):
        formula = request.env["qa.doc.formula"].browse(formula_id)
        if not formula.exists():
            return err("配方不存在或无权访问。", "not_found", 404)
        index = self._banlist_index()
        ingredients, hit, cas_missing = [], 0, 0
        for ing in formula.ingredient_ids.sorted(lambda r: (r.seq, r.id)):
            matches = self._match_ingredient(ing, index)
            if matches:
                hit += 1
            if not (ing.cas_no or "").strip():
                cas_missing += 1
            ingredients.append(
                {
                    "id": ing.id,
                    "seq": ing.seq,
                    "material_name_cn": s(ing.material_name_cn),
                    "material_name_en": s(ing.material_name_en),
                    "cas_no": s(ing.cas_no),
                    "cas_raw": s(ing.cas_raw),
                    "pct_flavor": ing.pct_flavor,
                    "pct_finished": ing.pct_finished,
                    "kind": ing.kind,
                    "kind_label": selection(ing, "kind"),
                    "status": "hit" if matches else "clear",
                    "status_label": "命中" if matches else "未见命中",
                    "matches": matches,
                }
            )
        total = len(ingredients)
        verdict, verdict_label = self._verdict(hit, total)
        return {
            "id": formula.id,
            "name": s(formula.name),
            "formula_type": formula.formula_type,
            "formula_type_label": selection(formula, "formula_type"),
            "product": m2o(formula.product_id),
            "flavor_code": s(formula.flavor_code),
            "variant": formula.variant,
            "variant_label": selection(formula, "variant"),
            "version": s(formula.version),
            "dosage_rate": formula.dosage_rate,
            "state": formula.state,
            "state_label": selection(formula, "state"),
            "effective_from": d(formula.effective_from),
            "source": m2o(formula.source_id),
            "note": s(formula.note),
            "ingredients": ingredients,
            "summary": {
                "total_count": total,
                "hit_count": hit,
                "clear_count": total - hit,
                "cas_missing": cas_missing,
                "verdict": verdict,
                "verdict_label": verdict_label,
                "compare_mode": "按 CAS 号 / 中文名 / 英文名与启用清单精确比对",
            },
            "banlists": list(index["versions"].values()),
        }

    # ---- 批次作业 -------------------------------------------------------- #
    @staticmethod
    def _ser_artifact(art):
        return {
            "id": art.id,
            "step_code": art.step_code,
            "market": art.market,
            "market_label": selection(art, "market"),
            "file_name": s(art.file_name),
            "file_size": art.file_size,
            "kind": art.kind,
            "kind_label": selection(art, "kind"),
            "path": s(art.path),
            "file_sha256": s(art.file_sha256),
            "generated_at": dt(art.generated_at),
        }

    def _ser_work(self, work, with_steps=False):
        steps = work.step_ids.sorted(lambda r: (r.seq, r.id))
        arts = work.artifact_ids
        by_step = {}
        for art in arts:
            by_step.setdefault(art.step_code, []).append(self._ser_artifact(art))
        payload = {
            "id": work.id,
            "name": s(work.name),
            "state": work.state,
            "state_label": selection(work, "state"),
            "batch": m2o(work.batch_id.sudo() if work.batch_id else None),
            "product": m2o(work.product_id),
            "lot_no": s(work.lot_no),
            "prod_date": d(work.prod_date),
            "trade_name": s(work.trade_name),
            "flavor_name": s(work.flavor_name),
            "flavor_code": s(work.flavor_code),
            "particle_size": s(work.particle_size),
            "unit_weight": s(work.unit_weight),
            "formula_customer": m2o(work.formula_customer_id),
            "formula_customs": m2o(work.formula_customs_id),
            "msds_date": d(work.msds_date),
            "msds_maker": s(work.msds_maker),
            "base": {
                "customer": bool(request.env["qa.doc.base"].find_for(work, "customer").line_ids),
                "customs": bool(request.env["qa.doc.base"].find_for(work, "customs").line_ids),
            },
            "formulas": {
                "customer": self._ser_formula_brief(work.formula_customer_id),
                "customs": self._ser_formula_brief(work.formula_customs_id),
            },
            "operator": m2o(work.operator_id),
            "note": s(work.note),
            "step_done_count": work.step_done_count,
            "step_total": work.step_total,
            "artifact_count": work.artifact_count,
            "screens": [self._ser_screen(sc) for sc in work.screen_ids.sorted(lambda r: r.market)],
            "pcts": [self._ser_pct(p) for p in work.pct_ids.sorted(lambda r: r.market)],
            "tds": [self._ser_tds(t) for t in work.tds_ids.sorted(lambda r: r.market)],
            "coa": self._ser_coa(work.coa_ids[:1]) if work.coa_ids else None,
            "msds": [self._ser_msds(m) for m in work.msds_ids.sorted(lambda r: (r.scope, r.lang))],
            "steps": [
                {
                    "id": st.id,
                    "seq": st.seq,
                    "code": st.code,
                    "label": selection(st, "code"),
                    "state": st.state,
                    "state_label": selection(st, "state"),
                    "conclusion": s(st.conclusion),
                    "note": s(st.note),
                    "updated_at": dt(st.updated_at),
                    "artifacts": by_step.get(st.code, []),
                }
                for st in steps
            ],
        }
        if with_steps:
            payload["artifacts"] = [self._ser_artifact(a) for a in arts]
        else:
            payload.pop("steps")
        return payload

    @http.route(API + "/artifacts", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def artifacts(self, **kw):
        """文档台账里的"批次产物"：所有生成的 docx/xlsx，作废单的也留着（标作废）。"""
        Art = request.env["qa.doc.batch.artifact"]
        args = request.httprequest.args
        base = []
        state = (args.get("work_state") or "").strip()
        if state:
            base.append(("work_id.state", "=", state))
        q = (args.get("q") or "").strip()
        if q:
            base += ["|", "|", ("file_name", "ilike", q),
                     ("work_id.name", "ilike", q), ("work_id.lot_no", "ilike", q)]
        domain = list(base)
        step = (args.get("step_code") or "").strip()
        if step:
            domain.append(("step_code", "=", step))
        market = (args.get("market") or "").strip()
        if market:
            domain.append(("market", "=", market))
        page, limit, offset = paging(30)
        total = Art.search_count(domain)
        # 分类计数（不受当前 step/market 筛选影响，方便页签显示条数）
        by_step, by_market = {}, {}
        for row in Art.search(base):
            by_step[row.step_code] = by_step.get(row.step_code, 0) + 1
            key = row.market or "none"
            by_market[key] = by_market.get(key, 0) + 1
        rows = Art.search(domain, order="id desc", limit=limit, offset=offset)
        return {
            "total": total, "page": page, "page_size": limit,
            "by_step": by_step, "by_market": by_market,
            "items": [
                dict(self._ser_artifact(a),
                     work={"id": a.work_id.id, "name": s(a.work_id.name),
                           "state": a.work_id.state,
                           "state_label": selection(a.work_id, "state"),
                           "lot_no": s(a.work_id.lot_no)})
                for a in rows
            ],
        }

    @staticmethod
    def _artifact_bytes(art):
        path = art.path or ""
        if path and os.path.exists(path):
            with open(path, "rb") as fh:
                return fh.read()
        return None

    @http.route(API + "/artifacts/<int:art_id>/file", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def artifact_file(self, art_id, **kw):
        """下载产物：优先读磁盘原件，磁盘没了就按所属文档重新生成。"""
        art = request.env["qa.doc.batch.artifact"].browse(art_id).exists()
        if not art:
            raise UserError("这个产物不存在或已删除。")
        data = self._artifact_bytes(art)
        if data is None:
            raise UserError("磁盘上的文件不在了，请在对应的步骤重新生成一次。")
        return {
            "file_name": art.file_name, "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    @staticmethod
    def _soffice_path():
        param = request.env["ir.config_parameter"].sudo().search(
            [("key", "=", "qa_docs.soffice_path")], limit=1)
        path = param.value if param else None
        if path and os.path.exists(path):
            return path
        for guess in (
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
            r"D:\LibreOffice\program\soffice.exe",
        ):
            if os.path.exists(guess):
                return guess
        return None

    def _to_pdf(self, data, file_name, prefix="qa_docs_pdf"):
        """任意 office/html 字节 -> PDF 字节（LibreOffice 无头转换；UCRT 补 PATH）。"""
        import pathlib
        import shutil
        import subprocess
        import tempfile

        soffice = self._soffice_path()
        if not soffice:
            raise UserError("服务器没装 LibreOffice，无法转 PDF。")
        suffix = os.path.splitext(file_name or "")[1] or ".docx"
        tmpdir = tempfile.mkdtemp(prefix=prefix)
        try:
            src_path = os.path.join(tmpdir, "src" + suffix)
            with open(src_path, "wb") as fh:
                fh.write(data)
            profile = os.path.join(odoo_config["data_dir"], "qa_docs", "lo_profile")
            os.makedirs(profile, exist_ok=True)
            env = dict(os.environ)
            ucrt = r"D:\odoo20\lo_ucrt"
            if os.path.isdir(ucrt):
                env["PATH"] = ucrt + os.pathsep + env.get("PATH", "")
            cmd = [soffice, "--headless", "--norestore", "--nofirststartwizard",
                   "-env:UserInstallation=" + pathlib.Path(profile).as_uri(),
                   "--convert-to", "pdf", "--outdir", tmpdir, src_path]
            proc = subprocess.run(cmd, capture_output=True, timeout=240, env=env)
            out_pdf = os.path.join(tmpdir, "src.pdf")
            if not os.path.exists(out_pdf):
                raise UserError("转 PDF 失败：%s" % (proc.stderr or b"")[:200].decode("utf-8", "ignore"))
            with open(out_pdf, "rb") as fh:
                return fh.read()
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    @http.route(API + "/artifacts/<int:art_id>/pdf", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def artifact_pdf(self, art_id, **kw):
        """docx/xlsx → PDF（LibreOffice 无头转换，按 sha256 缓存），网页里 1:1 看版式。"""
        import pathlib
        import shutil
        import subprocess
        import tempfile

        art = request.env["qa.doc.batch.artifact"].browse(art_id).exists()
        if not art:
            raise UserError("这个产物不存在或已删除。")
        data = self._artifact_bytes(art)
        if data is None:
            raise UserError("磁盘上的文件不在了，请在对应的步骤重新生成一次。")
        sha = hashlib.sha256(data).hexdigest()
        cache_dir = os.path.join(odoo_config["data_dir"], "qa_docs", "pdf_cache")
        os.makedirs(cache_dir, exist_ok=True)
        cached = os.path.join(cache_dir, sha + ".pdf")
        if os.path.exists(cached):
            with open(cached, "rb") as fh:
                pdf = fh.read()
            return {"file_name": os.path.splitext(art.file_name)[0] + ".pdf",
                    "size": len(pdf), "content_base64": base64.b64encode(pdf).decode("ascii"),
                    "cached": True}
        soffice = self._soffice_path()
        if not soffice:
            raise UserError("服务器没装 LibreOffice，暂时只能下载后用 Word 看（装好后可在系统参数 qa_docs.soffice_path 指定路径）。")
        pdf = self._to_pdf(data, art.file_name)
        with open(cached, "wb") as fh:
            fh.write(pdf)
        return {"file_name": os.path.splitext(art.file_name)[0] + ".pdf",
                "size": len(pdf), "content_base64": base64.b64encode(pdf).decode("ascii"),
                "cached": False}

    @http.route(API + "/batches/<int:work_id>/base/import", type="http", auth="user", methods=["POST"], csrf=False)
    def base_import(self, work_id, **kw):
        """色素成分：拖一张图/一份 xlsx → 认出基础料行 → 写入指定版本（客户版/海关版）。"""
        import os
        import tempfile

        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("色素成分上传只对资料组开放。")
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        upload = request.httprequest.files.get("file")
        if not upload:
            return err("没收到文件：把色素成分的图或 xlsx 拖进框里再点上传。")
        market = (request.httprequest.form.get("market") or "customer").strip()
        if market not in ("customer", "customs"):
            market = "customer"
        raw = upload.read()
        suffix = os.path.splitext(upload.filename or "")[1] or ".png"
        fd, path = tempfile.mkstemp(suffix=suffix)
        os.close(fd)
        try:
            with open(path, "wb") as fh:
                fh.write(raw)
            try:
                result = work.import_base_file(path, market=market, apply=True)
            except UserError as exc:
                self._archive_intake(work, "base", upload.filename or "基础料文件", raw,
                                     marker="导入失败：%s" % str(exc).splitlines()[0][:120])
                return err("识别失败：%s" % exc)
            except ValueError as exc:
                self._archive_intake(work, "base", upload.filename or "基础料文件", raw,
                                     marker="导入失败：%s" % str(exc).splitlines()[0][:120])
                return err("识别失败：%s" % exc)
            self._archive_intake(work, "base", upload.filename or "基础料文件", raw,
                                 parsed=result, marker="已写入基础料")
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        return ok(result)

    # ---- MSDS 第9部分：独立填写页（不用 Odoo 原生表单也能填） --------------- #
    @http.route("/qa/docs/msds/section9/<int:work_id>", type="http", auth="user", methods=["GET"])
    def msds_section9_page(self, work_id, **kw):
        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("这个页面只对资料组开放。")
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        fields = [
            ("msds_density", "密度", "g/cm3", work.msds_density or "", "如 1.02"),
            ("msds_solubility", "溶解度", "g/100gH2O", work.msds_solubility or "", "如 4.10"),
            ("msds_appearance", "外观", "颜色 + 剂型", work.msds_appearance or "", "如 青绿色胶囊"),
            ("msds_ph", "pH 值", "", work.msds_ph or "", "如 7.1"),
            ("msds_cap_mg", "单粒胶囊重", "mg", work.msds_cap_mg or "", "如 21.61"),
            ("msds_maker", "制表人", "", work.msds_maker or "",
             "如 李国澳；要英文写法可写 李国澳(Guoao,Li)"),
            ("msds_date", "制表日期", "", work.msds_date or "", "如 2026.11.26"),
        ]
        rows = []
        for name, label, unit, value, placeholder in fields:
            kind = "date" if name == "msds_date" else "text"
            rows.append(
                '<div class="row"><label>%s%s</label>'
                '<input type="%s" name="%s" value="%s" placeholder="%s"></div>'
                % (label, ('（%s）' % unit) if unit else "", kind, name,
                   value if not hasattr(value, "isoformat") else value.isoformat(),
                   placeholder)
            )
        back = "/web#id=%d&model=qa.doc.batch&view_type=form" % work.id
        html = (MSDS_PAGE
                .replace("__WORK__", work.name or "")
                .replace("__CSRF__", request.csrf_token())
                .replace("__ROWS__", "\n".join(rows))
                .replace("__BACK__", back))
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/msds/section9/<int:work_id>", type="http", auth="user",
                methods=["POST"], csrf=True)
    def msds_section9_save(self, work_id, **kw):
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        vals = {}
        for name in ("msds_density", "msds_solubility", "msds_appearance",
                     "msds_ph", "msds_cap_mg", "msds_maker", "msds_date"):
            if name in kw:
                vals[name] = (kw.get(name) or "").strip() or False
        if vals.get("msds_date") and isinstance(vals["msds_date"], str):
            try:
                vals["msds_date"] = fields.Date.to_date(vals["msds_date"])
            except Exception:                                    # noqa: BLE001
                vals.pop("msds_date")
        work.write(vals)
        return request.redirect("/web#id=%d&model=qa.doc.batch&view_type=form" % work.id)

    @http.route("/qa/docs/coa/<int:coa_id>/image/<string:which>", type="http", auth="user", methods=["GET"])
    def coa_image(self, coa_id, which, **kw):
        """CoA 的两张记录表原图（审核时对着看）。"""
        coa = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not coa:
            raise UserError("CoA 不存在或已删除。")
        if which == "lab":
            data, mime, name = coa.lab_image, "image/png", coa.lab_name or "lab.png"
        else:
            data, mime, name = coa.ident_image, "image/png", coa.ident_name or "ident.png"
        raw = _binary_content_bytes(data)
        if not raw:
            raise UserError("这张图没存下来（可能是老记录），重新传一次记录表即可。")
        return request.make_response(raw, headers=[
            ("Content-Type", mime),
            ("Content-Disposition", "inline; filename=\"%s\"" % name),
        ])

    @http.route("/qa/docs/coa/<int:coa_id>/view", type="http", auth="user", methods=["GET"])
    def coa_view(self, coa_id, **kw):
        """CoA 文档 → PDF 在浏览器里看（和产物「查看」同一套缓存）。"""
        coa = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not coa:
            raise UserError("CoA 不存在或已删除。")
        if not coa.file_path or not os.path.exists(coa.file_path):
            raise UserError("CoA 文件不在磁盘上了，点「查看/审核 CoA」里的「重新生成」或重新上传两张记录表。")
        art = request.env["qa.doc.batch.artifact"].search([
            ("work_id", "=", coa.work_id.id), ("file_name", "=", coa.file_name)], limit=1)
        if art:
            return self.artifact_view(art.id)
        raise UserError("找不到这份 CoA 的产物记录；到「查看产物文件」里看。")
    @http.route("/qa/docs/download/coa/<int:coa_id>", type="http", auth="user", methods=["GET"])
    def coa_download(self, coa_id, **kw):
        """下载 CoA 原文件（docx）。"""
        coa = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not coa:
            raise UserError("CoA 不存在或已删除。")
        path = coa.file_path
        if not path or not os.path.exists(path):
            raise UserError("CoA 文件不在磁盘上了，请重新上传两张记录表生成。")
        with open(path, "rb") as fh:
            data = fh.read()
        name = coa.file_name or os.path.basename(path)
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name) or "coa.docx"
        from urllib.parse import quote
        cd = "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (ascii_name, quote(name))
        return request.make_response(data, headers=[
            ("Content-Type", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            ("Content-Disposition", cd),
        ])

    @http.route("/qa/docs/download/coa/<int:coa_id>/image/<string:which>", type="http", auth="user", methods=["GET"])
    def coa_download_image(self, coa_id, which, **kw):
        """下载两张记录表原图。"""
        coa = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not coa:
            raise UserError("CoA 不存在或已删除。")
        if which == "lab":
            data, name = coa.lab_image, coa.lab_name or "lab.png"
        else:
            data, name = coa.ident_image, coa.ident_name or "ident.png"
        raw = _binary_content_bytes(data)
        if not raw:
            raise UserError("这张图没存下来，请重新上传记录表。")
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name) or "image"
        return request.make_response(raw, headers=[
            ("Content-Type", "application/octet-stream"),
            ("Content-Disposition", "attachment; filename=\"%s\"" % ascii_name),
        ])
    # ---- 「① 成分表/记录表」「① 色素成分」两个入口页 ---------------------- #
    @http.route("/qa/docs/choose/<int:work_id>/<string:group>", type="http", auth="user", methods=["GET"])
    def choose_page(self, work_id, group, **kw):
        """一个入口按钮 → 这页里再选具体动作（Odoo 表头不支持嵌套分组）。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        if group != "docs":
            # 色素成分已合并成一页式编辑页，旧的入口页 / 旧书签统一跳过去
            return request.redirect("/qa/docs/base/page/%d" % work.id)
        # 每一项：(标题, 说明, 上传页链接, 直接上传的接口或空, 提示行)
        if group == "docs":
            title = "① 成分表 / 记录表"
            extra = ('<div class="row"><label>香精编号（必填）</label>'
                     '<input id="code" value="%s" placeholder="如 SS-102398-5" ' % (work.flavor_code or "") +
                     'style="flex:1;padding:8px;border:1px solid #ccd2da;border-radius:6px"></div>'
                     '<div class="row"><label>批号</label>'
                     '<input id="lot" placeholder="可留空，如 261126-001" '
                     'style="flex:1;padding:8px;border:1px solid #ccd2da;border-radius:6px"></div>'
                     '<div class="row"><label>生产日期</label>'
                     '<input id="date" type="date" '
                     'style="flex:1;padding:8px;border:1px solid #ccd2da;border-radius:6px"></div>'
                     '<div class="row"><label>导入方式</label>'
                     '<label style="font-size:13px;color:#555"><input id="preview" type="checkbox"> '
                     '只预览不落库（不建批次、不改数据）</label></div>')
            items = [
                ("拖拽导入成分表", "把 xlsx 直接拖到这张卡片上，或点进去上传",
                 "/qa/docs/upload/batch/%d?kind=formula" % work.id,
                 "/api/v1/docs/batches/%d/formula/import" % work.id,
                 "支持拖入 .xlsx"),
                ("拖两张记录表", "把两张图拖到下面两个框里（左图一检测记录表、右图二标识记录表），或点卡片进入大页面",
                 "/qa/docs/upload/batch/%d?kind=coa" % work.id,
                 "/api/v1/docs/batches/%d/coa" % work.id, ""),
            ]
        else:
            title = "① 色素成分（基础料）"
            extra = ('<div class="hint" style="margin-bottom:6px">截图后在这页按 Ctrl+V 可直接粘贴识别</div>'
                     '<div class="row"><label>识图写到哪一版</label>'
                     '<select id="market" style="padding:6px 8px;border:1px solid #ccd2da;border-radius:6px">'
                     '<option value="customer">客户版</option><option value="customs">海关版</option>'
                     '</select></div>')
            items = [
                ("识图填色素成分", "把色素成分的图拖到这张卡片上，或点进去上传/粘贴",
                 "/qa/docs/upload/batch/%d?kind=base" % work.id,
                 "/api/v1/docs/batches/%d/base/import" % work.id,
                 "支持拖入图片 / xlsx"),
                ("手填 / 改色素成分", "打开基础料列表逐行改（主要成分 / 英文名 / CAS / 浓度%）",
                 "/qa/docs/base/prepare/%d" % work.id, "", ""),
                ("补英文名 / CAS", "按成分表同名原料 + 内置对照表把英文名和 CAS 补上",
                 "/qa/docs/base/enrich/%d" % work.id, "", ""),
            ]
        cards = []
        for label, desc, url, upload, od in items:
            attrs = ' data-link="%s"' % url
            if upload:
                attrs += ' data-upload="%s"' % upload
            hint = ('<div class="drop">%s</div>' % od) if od else ""
            cards.append('<div class="item"%s><div class="t">%s</div><div class="d">%s</div>%s</div>'
                         % (attrs, label, desc, hint))
        html = (CHOOSE_PAGE.replace("__TITLE__", title)
                .replace("__WORK__", work.name or "")
                .replace("__EXTRA__", extra)
                .replace("__ITEMS__", "".join(cards))
                .replace("__ID__", str(work.id)))
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/batches", type="http", auth="user", methods=["GET"])
    def batches_page(self, **kw):
        """批次查询已并回列表界面（列表自带筛选/分组），旧地址直接跳回去。"""
        return request.redirect("/web#action=218&model=qa.doc.batch&view_type=list")
        Work = request.env["qa.doc.batch"]
        q = (kw.get("q") or "").strip()
        state = (kw.get("state") or "").strip()
        product_id = (kw.get("product_id") or "").strip()
        date_from = (kw.get("date_from") or "").strip()
        date_to = (kw.get("date_to") or "").strip()
        domain = []
        if q:
            domain += ["|", "|", "|", "|",
                       ("name", "ilike", q), ("lot_no", "ilike", q),
                       ("trade_name", "ilike", q), ("flavor_name", "ilike", q),
                       ("product_id.name", "ilike", q)]
        if state:
            domain.append(("state", "=", state))
        if product_id.isdigit():
            domain.append(("product_id", "=", int(product_id)))
        if date_from:
            domain.append(("prod_date", ">=", date_from))
        if date_to:
            domain.append(("prod_date", "<=", date_to))
        works = Work.search(domain, order="id desc", limit=500)
        labels = dict(Work._fields["state"].selection)
        rows = []
        for w in works:
            rows.append(
                '<tr><td><a href="/web#id=%d&amp;model=qa.doc.batch&amp;view_type=form">%s</a></td>'
                '<td>%s</td><td>%s</td><td>%s</td><td>%s</td>'
                '<td><span class="tag %s">%s</span></td><td>%d</td></tr>'
                % (w.id, w.name or "", (w.product_id.display_name or ""), w.lot_no or "",
                   w.prod_date or "", w.trade_name or "", w.state, labels.get(w.state, w.state),
                   len(w.artifact_ids))
            )
        states = "".join('<option value="%s"%s>%s</option>' % (k, " selected" if k == state else "", v)
                         for k, v in (Work._fields["state"].selection or []))
        products = "".join('<option value="%s"%s>%s</option>' % (p.id, " selected" if str(p.id) == product_id else "", p.display_name)
                            for p in request.env["product.product"].search([], limit=300))
        html = (BATCH_PAGE.replace("__Q__", q).replace("__STATES__", states)
                .replace("__PRODUCTS__", products).replace("__DATE_FROM__", date_from)
                .replace("__DATE_TO__", date_to).replace("__ROWS__", "".join(rows) or '<tr><td colspan="7" style="color:#8a94a3">没有符合条件的作业单</td></tr>')
                .replace("__COUNT__", str(len(works)))
                .replace("__FILTER_TXT__", "、".join([x for x in [
                    ("关键词：" + q) if q else "",
                    ("状态：" + labels.get(state, state)) if state else "",
                    ("日期：" + date_from + " ~ " + date_to) if (date_from or date_to) else "",
                ] if x]) or "全部"))
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/help", type="http", auth="user", methods=["GET"])
    def help_page(self, **kw):
        return request.make_response(HELP_PAGE, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                         ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/about", type="http", auth="user", methods=["GET"])
    def about_page(self, **kw):
        """系统信息：各模块版本、数据库、Odoo 版本——升级/排查时先看这里。"""
        import odoo.release

        names = ["qa_docs", "qa_base", "platform_core", "qa_capsule", "qa_flavor"]
        mods = request.env["ir.module.module"].sudo().search([("name", "in", names)])
        by_name = {m.name: m for m in mods}
        rows = []
        for name in names:
            mod = by_name.get(name)
            rows.append(
                "<tr><td>%s</td><td>%s</td><td>%s</td></tr>"
                % (name,
                   mod.latest_version if mod else "未安装",
                   "已安装" if mod and mod.state == "installed" else (mod.state if mod else "—")))
        html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>系统信息</title><style>
body{font-family:system-ui,"Microsoft YaHei",sans-serif;max-width:760px;margin:40px auto;padding:0 16px;color:#1f2d3d}
h1{font-size:22px}table{border-collapse:collapse;width:100%%;margin:12px 0}
td,th{border:1px solid #dde3ea;padding:8px 10px;text-align:left;font-size:14px}
th{background:#f5f7fa}code{background:#f2f4f7;padding:1px 5px;border-radius:4px}
.note{background:#fff8e6;border:1px solid #ffe1a8;padding:10px 12px;border-radius:8px;font-size:14px}
</style></head><body>
<h1>成分合规工作台 · 系统信息</h1>
<table>
<tr><th>模块</th><th>版本</th><th>状态</th></tr>
%s
</table>
<p>Odoo 版本：<code>%s</code>　数据库：<code>%s</code></p>
<div class="note">
升级方法：停 Odoo → 用新版 <code>addons</code> 覆盖 → 
<code>python odoo-bin -c odoo.conf -d %s -u qa_docs --stop-after-init</code> → 启动。
</div>
<p style="margin-top:18px"><a href="/web">← 返回系统</a></p>
</body></html>""" % (
            "".join(rows), odoo.release.version, request.env.cr.dbname, request.env.cr.dbname)
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                    ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/base/page/<int:work_id>", type="http", auth="user", methods=["GET"])
    def base_page(self, work_id, **kw):
        """色素成分一页式编辑（识图 + 手改 + 补英文名 + 保存，不跳页）。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        html = (BASE_PAGE.replace("__WORK__", work.name or str(work.id))
                .replace("__ID__", str(work.id))
                .replace("__BACK__", "/web#id=%d&model=qa.doc.batch&view_type=form" % work.id))
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/base/prepare/<int:work_id>", type="http", auth="user", methods=["GET"])
    def base_prepare(self, work_id, **kw):
        """备好客户版/海关版两条基础料记录，然后打开列表页。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        Base = request.env["qa.doc.base"]
        for market in ("customer", "customs"):
            if not Base.find_for(work, market):
                Base.create({"work_id": work.id, "market": market, "source": "manual"})
        return request.redirect("/web#model=qa.doc.base&view_type=list")

    @http.route("/qa/docs/base/enrich/<int:work_id>", type="http", auth="user", methods=["GET"])
    def base_enrich(self, work_id, **kw):
        """补英文名/CAS，然后回基础料列表。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        try:
            work.action_enrich_base()
        except Exception:                                        # noqa: BLE001
            pass
        return request.redirect("/web#model=qa.doc.base&view_type=list")
    # ---- 文档模板：查看（转 PDF）/ 下载 ------------------------------------ #
    @http.route("/qa/docs/template/<int:tpl_id>/download", type="http", auth="user", methods=["GET"])
    def template_download(self, tpl_id, **kw):
        tpl = request.env["qa.doc.template"].browse(tpl_id).exists()
        if not tpl:
            raise UserError("模板不存在或已删除。")
        att = tpl.attachment_id
        if not att:
            raise UserError("这个模板没有附件文件。")
        data = _attachment_bytes(att)
        if not data:
            raise UserError("模板附件是空的。")
        return request.make_response(data, headers=[
            ("Content-Type", "application/octet-stream"),
            ("Content-Disposition", 'attachment; filename="%s"' % (att.name or "template.docx")),
        ])

    @http.route("/qa/docs/template/<int:tpl_id>/view", type="http", auth="user", methods=["GET"])
    def template_view(self, tpl_id, **kw):
        """模板文件转 PDF 在浏览器里看（和产物查看同一套缓存）。"""
        import shutil
        import tempfile

        tpl = request.env["qa.doc.template"].browse(tpl_id).exists()
        if not tpl:
            raise UserError("模板不存在或已删除。")
        att = tpl.attachment_id
        data = _attachment_bytes(att) if att else b""
        if not data:
            raise UserError("这个模板没有附件文件。")
        name = att.name or "template.docx"
        sha = hashlib.sha256(data).hexdigest()
        cache_dir = os.path.join(odoo_config["data_dir"], "qa_docs", "pdf_cache")
        os.makedirs(cache_dir, exist_ok=True)
        cached = os.path.join(cache_dir, sha + ".pdf")
        if os.path.exists(cached):
            with open(cached, "rb") as fh:
                payload = fh.read()
        else:
            payload = self._to_pdf(data, name, "qa_docs_tpl_")
            with open(cached, "wb") as fh:
                fh.write(payload)
        from urllib.parse import quote

        base = os.path.splitext(name)[0]
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", base) or "template"
        cd = 'inline; filename="%s.pdf"; filename*=UTF-8\'\'%s.pdf' % (ascii_name, quote(base))
        return request.make_response(payload, headers=[
            ("Content-Type", "application/pdf"),
            ("Content-Disposition", cd),
        ])

    @http.route("/qa/docs/view/artifact/<int:art_id>", type="http", auth="user", methods=["GET"])
    def artifact_view(self, art_id, **kw):
        """在浏览器里直接看产物：转成 PDF 内联返回（docx/xlsx 都走这条路）。"""
        import shutil
        import tempfile

        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("这个查看地址只对资料组开放。")
        art = request.env["qa.doc.batch.artifact"].browse(art_id).exists()
        if not art:
            raise UserError("这个产物不存在或已删除。")
        if not self._soffice_path():
            raise UserError("服务器没有 LibreOffice，无法预览；请先下载。")
        data = self._artifact_bytes(art)
        if data is None:
            raise UserError("磁盘上的文件不在了，请在对应步骤重新生成。")
        # 已经缓存过就直接给
        sha = hashlib.sha256(data).hexdigest()
        cache_dir = os.path.join(odoo_config["data_dir"], "qa_docs", "pdf_cache")
        os.makedirs(cache_dir, exist_ok=True)
        cached = os.path.join(cache_dir, sha + ".pdf")
        if os.path.exists(cached):
            with open(cached, "rb") as fh:
                payload = fh.read()
        else:
            payload = self._to_pdf(data, art.file_name, "qa_docs_view_")
            with open(cached, "wb") as fh:
                fh.write(payload)
        # 头字段只能是 latin-1：中文文件名走 RFC 5987 的 filename*，另给一个 ASCII 兜底名
        from urllib.parse import quote

        base_name = os.path.splitext(art.file_name or "file")[0]
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", base_name) or "file"
        cd = "inline; filename=\"%s.pdf\"; filename*=UTF-8''%s.pdf" % (ascii_name, quote(base_name))
        return request.make_response(payload, headers=[
            ("Content-Type", "application/pdf"),
            ("Content-Disposition", cd),
        ])

    @http.route("/qa/docs/download/artifact/<int:art_id>", type="http", auth="user", methods=["GET"])
    def artifact_raw(self, art_id, **kw):
        """原生视图里点「下载」直接拿到文件（不经过 JSON）。"""
        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("这个下载地址只对资料组开放。")
        art = request.env["qa.doc.batch.artifact"].browse(art_id).exists()
        if not art:
            raise UserError("这个产物不存在或已删除。")
        data = self._artifact_bytes(art)
        if data is None:
            raise UserError("磁盘上的文件不在了，请在对应步骤重新生成。")
        from urllib.parse import quote

        file_name = art.file_name or "file"
        base, ext = os.path.splitext(file_name)
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", base) or "file"
        cd = "attachment; filename=\"%s%s\"; filename*=UTF-8''%s" % (
            ascii_name, ext, quote(file_name))
        return request.make_response(
            data,
            headers=[
                ("Content-Type", "application/octet-stream"),
                ("Content-Disposition", cd),
            ],
        )

    @http.route("/qa/docs/print/batch/<int:work_id>", type="http", auth="user", methods=["GET"])
    def print_batch_pdf(self, work_id, **kw):
        """作业单打印：QWeb HTML → LibreOffice 转 PDF（本机没有 wkhtmltopdf）。"""
        import pathlib
        import shutil
        import subprocess
        import tempfile

        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("打印只对资料组开放。")
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        html, _kind = request.env["ir.actions.report"]._render_qweb_html(
            "qa_docs.report_qa_doc_batch", [work.id])
        soffice = self._soffice_path()
        if not soffice:
            raise UserError("服务器没有 LibreOffice，无法转 PDF。")
        payload = self._to_pdf(html, "print.html", "qa_docs_print_")
        return request.make_response(payload, headers=[
            ("Content-Type", "application/pdf"),
            ("Content-Disposition", 'inline; filename="print-%s.pdf"' % (work.name or work.id)),
        ])

    @http.route("/qa/docs/upload/batch/<int:work_id>", type="http", auth="user", methods=["GET"])
    def upload_page(self, work_id, **kw):
        """独立的拖拽上传页（不让自定义 OWL 控件碰主界面）：成分表 / 两张记录表。"""
        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("这个上传页只对资料组开放。")
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        kind = (kw.get("kind") or "formula").strip()
        if kind == "base":
            action_url = "/api/v1/docs/batches/%d/base/import" % work.id
            title = "① 拖色素成分的图/表进来 → 认出基础料（主要成分 / CAS / 浓度%）"
            fields = """
              <div class="row"><label>写到哪一版</label>
                <select id="market" style="flex:1;padding:8px;border:1px solid #ccd2da;border-radius:6px">
                  <option value="customer">客户版</option>
                  <option value="customs">海关版</option>
                </select></div>
              <div class="row"><label>也可以贴图</label>
                <span style="font-size:12px;color:#777">截图后在这页直接 Ctrl+V 粘贴图片</span></div>"""
        elif kind == "coa":
            action_url = "/api/v1/docs/batches/%d/coa" % work.id
            title = "拖两张记录表进来：带出批号/生产日期 + 出 CoA"
            # 两张图都从上面的拖拽区进（先放图一、再放图二），这里不再放重复的"选择文件"行
            fields = """
              <div class="row"><label>说明</label>
                <span style="font-size:12px;color:#777">先把检测记录表（图一）拖进上面的框，再拖标识记录表（图二）；两张齐了按钮才可点。生成后回作业单查看。</span></div>"""
        else:
            action_url = "/api/v1/docs/batches/%d/formula/import" % work.id
            title = "① 把成分表（xlsx）拖进来 → 导入"
            fields = """
              <div class="row"><label>成分表（xlsx）</label>
                <input type="file" id="xls" accept=".xlsx,.xls"></div>
              <div class="row"><label>香精编号</label>
                <input type="text" id="code" placeholder="如 SS-102398-5（表里认不出时必填）"></div>
              <div class="row"><label>批号（可选）</label>
                <input type="text" id="lot" placeholder="如 261126-001"></div>
              <div class="row"><label>生产日期（可选）</label>
                <input type="date" id="date"></div>"""
        if kind == "coa":
            html = (COA_PAGE.replace("__WORK__", work.name or str(work.id))
                    .replace("__ACTION__", action_url)
                    .replace("__BACK__", "/web#id=%d&model=qa.doc.batch&view_type=form" % work.id))
            return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])
        html = (PAGE_TEMPLATE.replace("__TITLE__", title)
                .replace("__ACTION__", action_url)
                .replace("__KIND__", kind)
                .replace("__FIELDS__", fields)
                .replace("__WORK__", work.name or str(work.id))
                .replace("__BACK__", "/web#id=%d&model=qa.doc.batch&view_type=form" % work.id))
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])

    @http.route(API + "/artifacts/<int:art_id>/preview", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def artifact_preview(self, art_id, **kw):
        """网页里看一眼：docx 抽段落与表格，xlsx 抽前几行。"""
        art = request.env["qa.doc.batch.artifact"].browse(art_id).exists()
        if not art:
            raise UserError("这个产物不存在或已删除。")
        data = self._artifact_bytes(art)
        if data is None:
            raise UserError("磁盘上的文件不在了，请在对应的步骤重新生成一次。")
        name = (art.file_name or "").lower()
        payload = {"file_name": art.file_name, "kind": "other", "blocks": []}
        try:
            if name.endswith(".docx"):
                from docx import Document as DocxDocument

                doc = DocxDocument(io.BytesIO(data))
                blocks = []
                for para in doc.paragraphs:
                    text = (para.text or "").strip()
                    if text:
                        blocks.append({"type": "p", "text": text})
                for table in doc.tables:
                    rows = []
                    for row in table.rows[:40]:
                        cells = [(c.text or "").strip() for c in row.cells]
                        rows.append(cells)
                    blocks.append({"type": "table", "rows": rows})
                # 页眉页脚单独抽出来（docx-preview 只渲染正文，页眉里的编码要单独给前端）
                header_lines, footer_lines = [], []
                for para in doc.sections[0].header.paragraphs:
                    text = (para.text or "").strip()
                    if text:
                        header_lines.append(text)
                for table in doc.sections[0].header.tables:
                    for row in table.rows:
                        joined = " ".join((c.text or "").strip() for c in row.cells).strip()
                        if joined:
                            header_lines.append(joined)
                try:
                    for para in doc.sections[0].footer.paragraphs:
                        text = (para.text or "").strip()
                        if text:
                            footer_lines.append(text)
                except Exception:  # noqa: BLE001
                    pass
                payload = {"file_name": art.file_name, "kind": "docx", "blocks": blocks,
                           "header": header_lines, "footer": footer_lines}
            elif name.endswith(".xlsx"):
                from openpyxl import load_workbook

                wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
                sheets = []
                for ws in wb.worksheets:
                    rows = []
                    for row in ws.iter_rows(max_row=60, values_only=True):
                        rows.append(["" if c is None else str(c) for c in row])
                    sheets.append({"name": ws.title, "rows": rows})
                payload = {"file_name": art.file_name, "kind": "xlsx", "sheets": sheets}
        except Exception as exc:  # noqa: BLE001
            payload = {"file_name": art.file_name, "kind": "other", "blocks": [],
                       "note": "解析失败：%s" % str(exc)[:120]}
        return payload

    @http.route(API + "/batches", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def batches(self, **kw):
        Work = request.env["qa.doc.batch"]
        args = request.httprequest.args
        domain = [("active", "=", True)]
        state = (args.get("state") or "").strip()
        if state:
            domain.append(("state", "=", state))
        # 作废单也留在列表里（数据库里保留，方便查看）；要只看作废就传 state=void
        q = (args.get("q") or "").strip()
        if q:
            domain += [
                "|", "|", "|",
                ("name", "ilike", q),
                ("lot_no", "ilike", q),
                ("flavor_name", "ilike", q),
                ("flavor_code", "ilike", q),
            ]
        page, limit, offset = paging(20)
        total = Work.search_count(domain)
        rows = Work.search(domain, order="id desc", limit=limit, offset=offset)
        all_works = Work.search([("active", "=", True)])
        return {
            "total": total,
            "page": page,
            "page_size": limit,
            "items": [self._ser_work(w) for w in rows],
            "steps_catalog": [
                {"code": c, "label": l}
                for c, l in request.env["qa.doc.batch.step"]._fields["code"].selection
            ],
            "stats": {
                "total": len(all_works),
                "running": len(all_works.filtered(lambda w: w.state == "running")),
                "done": len(all_works.filtered(lambda w: w.state == "done")),
                "draft": len(all_works.filtered(lambda w: w.state == "draft")),
                "artifacts": request.env["qa.doc.batch.artifact"].search_count(
                    [("work_id", "in", all_works.ids or [0])]
                ),
            },
        }

    @http.route(API + "/batches/<int:work_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def batch_detail(self, work_id, **kw):
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        return self._ser_work(work, with_steps=True)

    @http.route(
        API + "/batches/<int:work_id>/conclude",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_conclude(self, work_id, **kw):
        """定论：五步全部完成或跳过才允许收口；少哪一步就报哪一步。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        result = work.conclude()
        return {"result": result, "work": self._ser_work(work, with_steps=True)}

    @http.route(API + "/batches/<int:work_id>/void", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_void(self, work_id, **kw):
        """作废作业单：状态置已作废，并释放生产批次（同批次可以重新开单）。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        work.void_now()
        return self._ser_work(work, with_steps=True)

    @http.route(API + "/batches/<int:work_id>/params", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_params(self, work_id, **kw):
        """手填/改作业单参数：香型、香精编号、粒径、单粒重、批号、生产日期。

        正常应由成分表与两张记录表自动带出；这一步是给人补/改的口子（PCT 报「还差…」时用）。
        """
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        wvals = {}
        for key in ("trade_name", "flavor_name", "flavor_code", "particle_size", "unit_weight"):
            if key in data:
                wvals[key] = (data.get(key) or "").strip() or None
        if wvals:
            work.write(wvals)
        bvals = {}
        lot = (data.get("lot_no") or "").strip()
        if "lot_no" in data and lot and lot != "-":
            bvals["lot_no"] = lot
        prod_date = (data.get("production_date") or "").strip()
        if "production_date" in data and prod_date:
            bvals["production_date"] = prod_date
        if bvals and work.batch_id:
            work.batch_id.sudo().write(bvals)
        return self._ser_work(work, with_steps=True)

    @http.route(API + "/batches/blank", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_blank(self, **kw):
        """开一张空白作业单：产品/批次等第①步导入成分表时自动认（不弹任何表单）。"""
        data = body()
        work = request.env["qa.doc.batch"].create({
            "flavor_name": (data.get("flavor_name") or "").strip() or None,
            "flavor_code": (data.get("flavor_code") or "").strip() or None,
            "particle_size": (data.get("particle_size") or "").strip() or None,
            "unit_weight": (data.get("unit_weight") or "").strip() or None,
            "note": (data.get("note") or "").strip() or None,
        })
        return self._ser_work(work, with_steps=True)

    @http.route(API + "/pending-batches", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def pending_batches(self, **kw):
        """还没开作业单的批次：资料部认领用（产品/批号/日期都是现成的，不用再打一遍）。"""
        args = request.httprequest.args
        q = (args.get("q") or "").strip()
        batches = request.env["qa.doc.batch"].pending_batches()
        if q:
            low = q.lower()
            batches = batches.filtered(
                lambda b: low in (b.name or "").lower()
                or low in (b.lot_no or "").lower()
                or low in (b.product_id.name or "").lower()
                or low in (b.product_id.default_code or "").lower()
            )
        items = []
        for b in batches[:100]:
            items.append(
                {
                    "id": b.id,
                    "name": s(b.name),
                    "lot_no": s(b.lot_no),
                    "production_date": d(b.production_date),
                    "qty": b.qty,
                    "state": b.state,
                    "state_label": selection(b, "state"),
                    "product": {
                        "id": b.product_id.id,
                        "name": s(b.product_id.name),
                        "code": s(b.product_id.default_code),
                    },
                }
            )
        return {"total": len(batches), "items": items}

    @http.route(API + "/batches", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_create(self, **kw):
        data = body()
        Work = request.env["qa.doc.batch"]
        raw_batch = data.get("batch_id")
        if raw_batch:
            # 从已有批次开单：批次是上游建好的，这里只建作业单
            batch = request.env["qa.batch"].browse(int(raw_batch)).exists()
            if not batch:
                raise UserError("批次不存在。")
            if Work.search_count([("batch_id", "=", batch.id)]):
                raise UserError("该批次已有作业单，请直接在列表里打开。")
            work = Work.create(
                {
                    "batch_id": batch.id,
                    "flavor_name": (data.get("flavor_name") or "").strip() or None,
                    "flavor_code": (data.get("flavor_code") or "").strip() or None,
                    "particle_size": (data.get("particle_size") or "").strip() or None,
                    "unit_weight": (data.get("unit_weight") or "").strip() or None,
                    "note": (data.get("note") or "").strip() or None,
                }
            )
            payload = self._ser_work(work, with_steps=True)
            payload["product_created"] = False
            return payload
        raw_product = data.get("product_id")
        product_text = (data.get("product_text") or "").strip()
        created = False
        if product_text:
            # 操作人员自己填「编号 品名」；库里没有就建一个产品（不再逼人去下拉里挑）
            product, created = Work.resolve_product(product_text)
        elif raw_product:
            product = request.env["product.product"].browse(int(raw_product)).exists()
            if not product:
                raise UserError("产品不存在。")
        else:
            raise UserError("请填产品（编号 + 品名）。")
        lot_no = (data.get("lot_no") or "").strip() or None
        prod_date = (data.get("production_date") or "").strip() or None
        Batch = request.env["qa.batch"]
        batch = Batch.find_batch("capsule", product.id, lot_no, prod_date)
        if not batch:
            batch = Batch.create(
                {
                    "batch_type": "capsule",
                    "product_id": product.id,
                    "lot_no": lot_no or "-",
                    "production_date": prod_date,
                    "state": "running",
                }
            )
        if request.env["qa.doc.batch"].search_count([("batch_id", "=", batch.id)]):
            raise UserError("该批次已有作业单，请直接在列表里打开。")
        work = request.env["qa.doc.batch"].create(
            {
                "batch_id": batch.id,
                "flavor_name": (data.get("flavor_name") or "").strip() or None,
                "flavor_code": (data.get("flavor_code") or "").strip() or None,
                "particle_size": (data.get("particle_size") or "").strip() or None,
                "unit_weight": (data.get("unit_weight") or "").strip() or None,
                "note": (data.get("note") or "").strip() or None,
            }
        )
        payload = self._ser_work(work, with_steps=True)
        payload["product_created"] = created
        return payload

    @http.route(
        API + "/batches/<int:work_id>/steps/<string:code>",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_step_update(self, work_id, code, **kw):
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        step = work.step_ids.filtered(lambda r: r.code == code)
        if not step:
            raise UserError("没有这一步：%s" % code)
        data = body()
        vals = {}
        if data.get("state"):
            if data["state"] not in dict(
                request.env["qa.doc.batch.step"]._fields["state"].selection
            ):
                raise UserError("步骤状态不合法：%s" % data["state"])
            vals["state"] = data["state"]
        if "conclusion" in data:
            vals["conclusion"] = (data.get("conclusion") or "").strip() or None
        if "note" in data:
            vals["note"] = (data.get("note") or "").strip() or None
        if vals:
            step.write(vals)
        work._sync_state()
        return self._ser_work(work, with_steps=True)

    @http.route(
        API + "/batches/<int:work_id>/artifacts",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_artifact_add(self, work_id, **kw):
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        step_code = (data.get("step_code") or "").strip()
        if step_code not in dict(request.env["qa.doc.batch.step"]._fields["code"].selection):
            raise UserError("请指定产物属于哪一步。")
        file_name = (data.get("file_name") or "").strip()
        if not file_name:
            raise UserError("请填文件名。")
        request.env["qa.doc.batch.artifact"].create(
            {
                "work_id": work.id,
                "step_code": step_code,
                "market": data.get("market") or "none",
                "file_name": file_name,
                "file_size": int(data.get("file_size") or 0),
                "kind": data.get("kind") or "docx",
                "path": (data.get("path") or "").strip() or None,
                "file_sha256": (data.get("file_sha256") or "").strip() or None,
            }
        )
        return self._ser_work(work, with_steps=True)

    # ---- ① 成分核对 ------------------------------------------------------ #
    @staticmethod
    def _ser_screen_line(r):
        return {
            "id": r.id,
            "seq": r.seq,
            "variant": r.variant,
            "variant_label": selection(r, "variant"),
            "flavor_code_label": s(r.flavor_code_label),
            "product_text": s(r.product_text),
            "name_cn": s(r.name_cn),
            "name_en": s(r.name_en),
            "cas_no": s(r.cas_no),
            "cas_missing": bool(r.cas_missing),
            "pct": r.pct,
            "verdict": r.verdict,
            "verdict_label": selection(r, "verdict"),
            "entry": s(r.entry_display),
            "list_code": s(r.list_code),
            "basis": s(r.basis),
            "score": r.score,
            "score_pct": int(round((r.score or 0) * 100)) if r.verdict == "suspect" else None,
            "reason": s(r.reason),
            "severity": r.severity,
            "severity_label": selection(r, "severity"),
        }

    def _ser_screen(self, screen, with_lines=False):
        payload = {
            "id": screen.id,
            "name": s(screen.name),
            "market": screen.market,
            "market_label": selection(screen, "market"),
            "list_codes": s(screen.list_codes),
            "list_text": s(screen.list_text),
            "verdict_label": s(screen.verdict_label),
            "counts": {
                "total": screen.total_count,
                "hit": screen.hit_count,
                "suspect": screen.suspect_count,
                "clear": screen.clear_count,
                "cas_missing": screen.cas_missing_count,
            },
            "run_at": dt(screen.run_at),
            "operator": m2o(screen.operator_id),
            "formulas": [m2o(f) for f in screen.formula_ids],
            "file": {
                "name": s(screen.file_name),
                "size": screen.file_size,
                "sha256": s(screen.file_sha256),
                "path": s(screen.file_path),
            }
            if screen.file_name
            else None,
        }
        if with_lines:
            lines = screen.line_ids.sorted(lambda r: (r.seq, r.id))
            payload["lines"] = [self._ser_screen_line(r) for r in lines]
            suspects, order = {}, []
            for r in lines:
                if r.verdict != "suspect":
                    continue
                key = (r.canonical_name or r.name_cn, r.entry_display)
                got = suspects.get(key)
                if got is None:
                    got = suspects[key] = {
                        "name_cn": s(r.name_cn),
                        "cas_no": s(r.cas_no),
                        "pct": r.pct,
                        "entry": s(r.entry_display),
                        "score": r.score,
                        "score_pct": int(round((r.score or 0) * 100)),
                        "severity": r.severity,
                        "severity_label": selection(r, "severity"),
                        "reason": s(r.reason),
                        "rows": 0,
                        "flavors": [],
                    }
                    order.append(key)
                got["rows"] += 1
                if r.flavor_code_label not in got["flavors"]:
                    got["flavors"].append(r.flavor_code_label)
            payload["suspects"] = [suspects[k] for k in order]
        return payload

    @http.route(API + "/batches/<int:work_id>/screen", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_screen_run(self, work_id, **kw):
        """按口径跑核对：数据库配方成分 × 启用清单，落库并出表。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        markets = data.get("markets") or [m for m, _l in request.env["qa.doc.screen"]._fields["market"].selection]
        if not isinstance(markets, list) or not markets:
            raise UserError("请指定核对口径。")
        Screen = request.env["qa.doc.screen"]
        screens = []
        for market in markets:
            if market not in dict(Screen._fields["market"].selection):
                raise UserError("核对口径不合法：%s" % market)
            screens.append(Screen.run_for_work(work, market))
        return {
            "screens": [self._ser_screen(sc, with_lines=True) for sc in screens],
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/screens/<int:screen_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def screen_detail(self, screen_id, **kw):
        screen = request.env["qa.doc.screen"].browse(screen_id).exists()
        if not screen:
            raise UserError("核对记录不存在或无权访问。")
        return self._ser_screen(screen, with_lines=True)

    @http.route(API + "/screens/<int:screen_id>/export", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def screen_export(self, screen_id, **kw):
        """按库里现存的结论重新出表，前端解 base64 直接下载。"""
        screen = request.env["qa.doc.screen"].browse(screen_id).exists()
        if not screen:
            raise UserError("核对记录不存在或无权访问。")
        file_name, data = screen.export_bytes()
        return {
            "file_name": file_name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    # ---- ① 前置：成分表导入（配方行） ----------------------------------- #
    @http.route(
        API + "/batches/<int:work_id>/formula/blocks", type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_formula_blocks(self, work_id, **kw):
        """成分表里有哪些配方块：给「选配方」窗口列出来（只读，不写库）。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        path, file_name = self._save_upload(exts=(".xlsx", ".xlsm"))
        try:
            book = formula_sheet.load(path)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        scope_label = {"customer": "客户", "customs": "海关"}
        blocks = []
        for b in book["blocks"]:
            blocks.append({
                "product": s(b.get("product_raw")),
                "code": s(b.get("code")),
                "flavor_raw": s(b.get("flavor_raw")),
                "scope": b.get("scope") or "",
                "scope_label": scope_label.get(b.get("scope") or "", b.get("scope") or "未标口径"),
                "rows": b.get("count") or 0,
                "pct_finished_sum": b.get("pct_finished_sum"),
                "pct_flavor_sum": b.get("pct_flavor_sum"),
            })
        return {"file_name": file_name, "sheet": book.get("sheet"), "blocks": blocks}

    @http.route(
        API + "/batches/<int:work_id>/formula/import",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_formula_import(self, work_id, **kw):
        """上传调香师的成分表 → 读成客户版/海关版配方行。

        默认只预览（dry run），表单字段 apply=1 才真落库。落库是整份替换：
        同一产品+香精编号+版本的旧行会被新的替代，kind（载体）沿用。
        """
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        path, file_name = self._save_upload(exts=(".xlsx", ".xlsm"))
        raw = (request.httprequest.form.get("apply") or "").strip().lower()
        apply = raw in ("1", "true", "yes", "on")
        lot_no = (request.httprequest.form.get("lot_no") or "").strip() or None
        prod_date = (request.httprequest.form.get("production_date") or "").strip() or None
        # 第①步那张「作业单参数」卡：导入前先把香精编号/名称、粒径、单粒重写进作业单
        force_product = (request.httprequest.form.get("block_product") or "").strip() or None
        # 上传页填的「香精编号」是写作业单用的，不是用来挑成分表区块的（挑区块用 product_raw/code 只有当用户明确选了区块）
        force_code = (request.httprequest.form.get("block_code") or "").strip() or None
        params = {}
        for key, fld in (("flavor_code", "flavor_code"), ("flavor_name", "flavor_name"),
                         ("particle_size", "particle_size"), ("unit_weight", "unit_weight")):
            val = (request.httprequest.form.get(key) or "").strip()
            if val:
                params[fld] = val
        if params:
            work.write(params)
        try:
            summary = work.import_formula_sheet(
                path, apply=apply, file_name=file_name,
                lot_no=lot_no, production_date=prod_date,
                force_product=force_product, force_code=force_code,
            )
            try:
                with open(path, "rb") as fh:
                    _raw_formula = fh.read()
            except OSError:
                _raw_formula = b""
            self._archive_intake(work, "formula", file_name, _raw_formula,
                                 parsed=summary,
                                 marker="已写入配方" if apply else "仅预览")
        except UserError as exc:
            msg = str(exc)
            # 失败的导入也留一条，回头知道当时传的是哪份表、报的什么错
            self._archive_intake(work, "formula", file_name,
                                 self._read_file_bytes(path),
                                 marker="导入失败：%s" % msg.splitlines()[0][:120])
            # 「成分表里有 N 套配方」：把候选块带回去，让页面点选后重传（同一份文件）
            if "认不准用哪一套" in msg:
                blocks = list(work.formula_candidates or [])
                if not blocks:                       # 老代码路径：从报错文本里抠
                    for line in msg.splitlines():
                        line = line.strip()
                        if not line.startswith("·"):
                            continue
                        m = re.match(r"^·\s*(.*?)\s*→\s*(.*?)（(\d+) 行）$", line)
                        if m:
                            blocks.append({"product": m.group(1).strip(),
                                           "code": m.group(2).strip(),
                                           "rows": int(m.group(3))})
                # 走正常返回（@api 装饰器会把 dict 包成 {"ok": true, "data": ...}），
                # 页面据 data.ambiguous_blocks 渲染候选列表
                return {"ambiguous_blocks": blocks, "ambiguous_message": msg}
            raise
        except ValueError as exc:
            self._archive_intake(work, "formula", file_name,
                                 self._read_file_bytes(path),
                                 marker="导入失败：%s" % str(exc).splitlines()[0][:120])
            raise UserError(str(exc)) from exc
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        return {
            "summary": summary,
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(
        API + "/batches/<int:work_id>/formula/fill-cas",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_fill_cas(self, work_id, **kw):
        """配方行缺 CAS 的，按许可添加剂名录（YQ 52/53）按名字补；默认只预览。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        raw = data.get("apply")
        apply = raw in (True, 1, "1", "true", "yes", "on")
        result = work.fill_missing_cas(apply=apply)
        return {"result": result, "work": self._ser_work(work, with_steps=True)}

    @staticmethod
    def _ser_formula_brief(rec):
        """配方在作业单上的摘要：哪一版、多少行（界面显示已导入用）。"""
        if not rec:
            return None
        return {
            "id": rec.id,
            "name": s(rec.name),
            "variant": rec.variant,
            "variant_label": selection(rec, "variant"),
            "rows": len(rec.ingredient_ids),
            "flavor_code": s(rec.flavor_code),
        }

    # ---- ③ MSDS --------------------------------------------------------- #
    @staticmethod
    def _ser_msds(rec, with_rows=False):
        payload = {
            "id": rec.id,
            "name": s(rec.name),
            "scope": rec.scope,
            "scope_label": selection(rec, "scope"),
            "lang": rec.lang,
            "lang_label": selection(rec, "lang"),
            "state": rec.state,
            "state_label": selection(rec, "state"),
            "template_text": s(rec.template_text),
            "product_code": s(rec.product_code),
            "flavor": s(rec.flavor),
            "row_count": rec.row_count,
            "missing": rec.missing,
            "hazard_text": s(rec.hazard_text),
            "warnings": [w for w in (rec.warn_text or "").splitlines() if w.strip()],
            "run_at": dt(rec.run_at),
            "operator": m2o(rec.operator_id),
            "file": {
                "name": s(rec.file_name),
                "size": rec.file_size,
                "sha256": s(rec.file_sha256),
                "path": s(rec.file_path),
            }
            if rec.file_name
            else None,
        }
        if with_rows:
            payload["rows"] = rec.rows or []
            payload["tox"] = rec.tox or {}
            payload["hazard"] = rec.hazard_json or {}
        return payload

    @http.route(API + "/batches/<int:work_id>/msds", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_msds_run(self, work_id, **kw):
        """一次出四份 MSDS：客户版/海关版 × 中文/英文。

        第 9 部分那几个数（密度/溶解度/单粒胶囊重/外观/pH/制表人）随请求带上来，
        先存到作业单再填表——下次重出还用这套值。
        """
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        mapping = {
            "density": "msds_density",
            "solubility": "msds_solubility",
            "cap_mg": "msds_cap_mg",
            "appearance": "msds_appearance",
            "ph": "msds_ph",
            "maker": "msds_maker",
        }
        vals = {}
        if "date" in data:
            raw = str(data.get("date") or "").strip()
            vals["msds_date"] = raw or None
        for key, fld in mapping.items():
            if key in data:
                vals[fld] = (str(data.get(key) or "").strip() or None)
        if vals:
            work.write(vals)
        recs = request.env["qa.doc.msds"].run_for_work(work)
        return {
            "msds": [self._ser_msds(rec, with_rows=True) for rec in recs],
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/msds/<int:msds_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def msds_detail(self, msds_id, **kw):
        rec = request.env["qa.doc.msds"].browse(msds_id).exists()
        if not rec:
            raise UserError("这份 MSDS 不存在或无权访问。")
        return self._ser_msds(rec, with_rows=True)

    @http.route(API + "/msds/<int:msds_id>/export", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def msds_export(self, msds_id, **kw):
        rec = request.env["qa.doc.msds"].browse(msds_id).exists()
        if not rec:
            raise UserError("这份 MSDS 不存在或无权访问。")
        file_name, data = rec.export_bytes()
        return {
            "file_name": file_name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    # ---- ④ CoA ---------------------------------------------------------- #
    @staticmethod
    def _ser_coa(rec, with_values=False):
        if not rec:
            return None
        payload = {
            "id": rec.id,
            "name": s(rec.name),
            "state": rec.state,
            "state_label": selection(rec, "state"),
            "lab_name": s(rec.lab_name),
            "ident_name": s(rec.ident_name),
            "flavor": s(rec.flavor),
            "product_code": s(rec.product_code),
            "lot": s(rec.lot),
            "issue": s(rec.issue),
            "missing": [w for w in (rec.missing_text or "").split("、") if w],
            "warnings": [w for w in (rec.warn_text or "").splitlines() if w.strip()],
            "run_at": dt(rec.run_at),
            "operator": m2o(rec.operator_id),
            "file": {
                "name": s(rec.file_name),
                "size": rec.file_size,
                "sha256": s(rec.file_sha256),
                "path": s(rec.file_path),
            }
            if rec.file_name
            else None,
        }
        if with_values:
            payload["values"] = rec.values or {}
            payload["parts"] = rec.parts or {}
            payload["trace"] = rec.trace or {}
        return payload

    @http.route(API + "/batches/<int:work_id>/coa", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_coa_run(self, work_id, **kw):
        """两张记录表（图一/图二）→ 一份英文 CoA。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        lab_path, lab_name = self._save_upload(field_name="lab")
        try:
            ident_path, ident_name = self._save_upload(field_name="ident")
        except Exception:
            try:
                os.remove(lab_path)
            except OSError:
                pass
            raise
        issue = (request.httprequest.form.get("issue") or "").strip() or None
        _lab_raw = _ident_raw = b""
        try:
            result = request.env["qa.doc.coa"].run_for_work(
                work, lab_path, ident_path, interpreter=self._ocr_python(),
                issue=issue, lab_name=lab_name, ident_name=ident_name,
            )
            # 先把两张原图读进来（下面的 finally 会把临时文件删掉）
            try:
                with open(lab_path, "rb") as fh:
                    _lab_raw = fh.read()
                with open(ident_path, "rb") as fh:
                    _ident_raw = fh.read()
            except OSError:
                _lab_raw = _ident_raw = b""
        except ValueError as exc:
            _lab_raw = self._read_file_bytes(lab_path)
            _ident_raw = self._read_file_bytes(ident_path)
            _why = "导入失败：%s" % str(exc).splitlines()[0][:120]
            self._archive_intake(work, "lab", lab_name, _lab_raw, marker=_why)
            self._archive_intake(work, "ident", ident_name, _ident_raw, marker=_why)
            raise UserError(str(exc)) from exc
        finally:
            for path in (lab_path, ident_path):
                try:
                    os.remove(path)
                except OSError:
                    pass
        _rec = work.coa_ids[:1]
        _parts = (_rec.parts or {}) if _rec else {}
        # CoA 记录里已经存了两张原图（coa.lab_image / ident_image），导入资料直接
        # 挂这两个现成附件，不再复制一份，省一半空间
        _att = request.env["ir.attachment"].sudo()
        _lab_att = _ident_att = _att.browse()
        if _rec:
            _lab_att = _att.search([
                ("res_model", "=", "qa.doc.coa"), ("res_id", "=", _rec.id),
                ("res_field", "=", "lab_image")], limit=1)
            _ident_att = _att.search([
                ("res_model", "=", "qa.doc.coa"), ("res_id", "=", _rec.id),
                ("res_field", "=", "ident_image")], limit=1)
        self._archive_intake(work, "lab", lab_name, _lab_raw,
                             parsed=_parts.get("lab"), marker="已生成 CoA",
                             attachment=_lab_att or None)
        self._archive_intake(work, "ident", ident_name, _ident_raw,
                             parsed=_parts.get("ident"), marker="已生成 CoA",
                             attachment=_ident_att or None)
        rec = work.coa_ids[:1]
        return {
            "coa": self._ser_coa(rec, with_values=True),
            "result": result["coa"],
            "work": self._ser_work(work, with_steps=True),
        }

    COA_FIELDS = (
        ("product_code", "产品编号", "PRODUCT CODE"),
        ("lot", "生产批次", "LOT NUMBER"),
        ("description", "品名（香型 + 剂型）", "DESCRIPTION"),
        ("appearance", "外观（颜色 + 剂型）", "Appearance (Visual)"),
        ("odor", "气味", "Odor (Olfactory)"),
        ("mfg", "生产日期", "Manufacturing Date"),
        ("exp", "有效期", "Expiry Date"),
        ("retest", "复检日期", "Retest Date"),
        ("shelf_life", "保质期", "Shelf Life"),
        ("packaging", "包装规格", "Packaging"),
        ("click_avg", "压力值均值", "Average Resistance To Click(N)"),
        ("click_spec", "压力值范围", "Resistance To Click · 规格列"),
        ("click_rate", "压力值合格率%", "Resistance To Click · 实测列"),
        ("break_spec", "压陷量范围", "Breakage · 规格列"),
        ("break_result", "压陷量实测", "Breakage · 实测列"),
        ("diameter_avg", "粒径均值", "Average Diameter(mm)"),
        ("diameter_spec", "粒径范围", "Diameter · 规格列"),
        ("diameter_rate", "粒径合格率%", "Diameter · 实测列"),
        ("weight_spec", "单粒重范围", "Single Weight · 规格列"),
        ("weight_result", "单粒重实测", "Single Weight · 实测列"),
        ("shape_spec", "粒形规格", "Shape · 规格列"),
        ("shape_result", "粒形实测", "Shape · 实测列"),
        ("issue", "签发日期", "Issue Date"),
        ("lister", "制表人", "Lister"),
        ("audit", "审核人", "Audit"),
    )
    _COA_SOURCE = {"lab": "图一", "ident": "图二", "calc": "推算"}

    @classmethod
    def _coa_rows(cls, rec):
        """「CoA 上印什么」那张表：值 + 从哪儿来（记录表项 ↔ CoA 行）。"""
        vals = rec.values or {}
        trace = rec.trace or {}
        rows = []
        for key, item_label, line_label in cls.COA_FIELDS:
            if key not in vals:
                continue
            rows.append({
                "key": key,
                "item": item_label,
                "line": line_label,
                "value": s(vals.get(key)),
                "source": cls._COA_SOURCE.get(trace.get(key), "手填"),
            })
        return rows

    @http.route(API + "/coa/<int:coa_id>/values", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def coa_values(self, coa_id, **kw):
        """存「CoA 上印什么」表里改过的值，并按新值重出一份 docx。"""
        rec = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not rec:
            raise UserError("这份 CoA 不存在或无权访问。")
        data = body()
        rec.update_values(data.get("values") or {})
        return {"coa": self._ser_coa(rec, with_values=True), "rows": self._coa_rows(rec)}

    @http.route(API + "/coa/<int:coa_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def coa_detail(self, coa_id, **kw):
        rec = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not rec:
            raise UserError("这份 CoA 不存在或无权访问。")
        payload = self._ser_coa(rec, with_values=True)
        payload["rows"] = self._coa_rows(rec)
        return payload

    @http.route(API + "/coa/<int:coa_id>/export", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def coa_export(self, coa_id, **kw):
        rec = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not rec:
            raise UserError("这份 CoA 不存在或无权访问。")
        file_name, data = rec.export_bytes()
        return {
            "file_name": file_name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    # ---- ⑤ TDS ---------------------------------------------------------- #
    @staticmethod
    def _ser_tds(rec, with_lines=False):
        payload = {
            "id": rec.id,
            "name": s(rec.name),
            "market": rec.market,
            "market_label": selection(rec, "market"),
            "state": rec.state,
            "state_label": selection(rec, "state"),
            "template": {
                "id": rec.template_id.id if rec.template_id else None,
                "name": s(rec.template_id.name),
                "version": s(rec.template_id.version),
                "text": s(rec.template_text),
            },
            "coa_name": s(rec.coa_name),
            "flavor": s(rec.flavor),
            "product_code": s(rec.product_code),
            "lot": s(rec.lot),
            "issue": s(rec.issue),
            "header_date": s(rec.header_date),
            "qc_rows": rec.qc_rows,
            "ing_rows": rec.ing_rows,
            "ing_total": rec.ing_total,
            "warnings": [w for w in (rec.warn_text or "").splitlines() if w.strip()],
            "run_at": dt(rec.run_at),
            "operator": m2o(rec.operator_id),
            "file": {
                "name": s(rec.file_name),
                "size": rec.file_size,
                "sha256": s(rec.file_sha256),
                "path": s(rec.file_path),
            }
            if rec.file_name
            else None,
        }
        if with_lines:
            payload["components"] = rec.components or []
            payload["qc"] = rec.qc or []
        return payload

    @http.route(API + "/batches/<int:work_id>/tds", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_tds_run(self, work_id, **kw):
        """上传一份 CoA（docx）→ 客户版 + 海关版两份 TDS。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        path, file_name = self._save_upload(exts=(".docx",))
        try:
            if not file_name.lower().endswith(".docx"):
                raise UserError("TDS 要的是一份 CoA 的 .docx（.doc 请先另存为 .docx）。")
            result = request.env["qa.doc.tds"].run_for_work(work, path, coa_name=file_name)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        recs = request.env["qa.doc.tds"].search([("work_id", "=", work.id)], order="market")
        return {
            "tds": [self._ser_tds(t, with_lines=True) for t in recs],
            "result": result,
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/batches/<int:work_id>/tds/from-coa", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_tds_from_coa(self, work_id, **kw):
        """第④步已经出过 CoA：直接拿那份出两份 TDS，不用人再拖一遍。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        coa = work.coa_ids[:1]
        if not coa:
            raise UserError("这张单还没出过 CoA：先去第④步把两张记录表拖进去，或在这里拖一份客户给的 CoA。")
        file_name, payload = coa.export_bytes()
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".docx")
        try:
            tmp.write(payload)
            tmp.close()
            result = request.env["qa.doc.tds"].run_for_work(work, tmp.name, coa_name=file_name)
        finally:
            try:
                os.remove(tmp.name)
            except OSError:
                pass
        recs = request.env["qa.doc.tds"].search([("work_id", "=", work.id)], order="market")
        return {
            "tds": [self._ser_tds(t, with_lines=True) for t in recs],
            "result": result,
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/tds/<int:tds_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def tds_detail(self, tds_id, **kw):
        rec = request.env["qa.doc.tds"].browse(tds_id).exists()
        if not rec:
            raise UserError("这份 TDS 不存在或无权访问。")
        return self._ser_tds(rec, with_lines=True)

    @http.route(API + "/tds/<int:tds_id>/export", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def tds_export(self, tds_id, **kw):
        rec = request.env["qa.doc.tds"].browse(tds_id).exists()
        if not rec:
            raise UserError("这份 TDS 不存在或无权访问。")
        file_name, data = rec.export_bytes()
        return {
            "file_name": file_name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    # ---- ② 前置：基础料（色素）成分 ------------------------------------ #
    def _base_template_rows(self, market):
        """模板里那几行基础料 + 合计（页面「照模板」那一栏要显示的东西）。"""
        Pct = request.env["qa.doc.pct"]
        src, _label, _tpl = Pct._template_for(market)
        rows = pct_service.template_base_rows(src)
        return rows, round(sum(float(r["pct"] or 0) for r in rows), 3)

    def _ser_base_market(self, work, market):
        Base = request.env["qa.doc.base"]
        rec = Base.find_for(work, market)
        template_rows, template_total = self._base_template_rows(market)
        default = request.env["qa.doc.base.default"].find_for(work.product_id, market)
        default_payload = (
            {
                "id": default.id,
                "source": default.source,
                "source_label": selection(default, "source"),
                "note": s(default.note),
                "line_count": default.line_count,
                "total_ratio": default.total_ratio,
                "rows": default.rows(),
            }
            if default
            else None
        )
        payload = {
            "market": market,
            "market_label": dict(Base._fields["market"].selection).get(market, market),
            "saved": bool(rec),
            "source": rec.source if rec else None,
            "source_label": selection(rec, "source") if rec else None,
            "note": s(rec.note) if rec else None,
            "line_count": rec.line_count if rec else 0,
            "total_ratio": rec.total_ratio if rec else 0.0,
            "total_ok": bool(rec.total_ok) if rec else False,
            "rows": [
                {"seq": line.seq, "cn": s(line.name_cn), "en": s(line.name_en),
                 "pct": "%.3f" % (line.ratio or 0.0), "cas": s(line.cas_no)}
                for line in (rec.line_ids.sorted(lambda r: (r.seq, r.id)) if rec else [])
            ],
            "template_rows": template_rows,
            "template_total": template_total,
            # 产品默认值（新建作业单时会带出来这份）与「这一批跟默认值差在哪」
            "default": default_payload,
            "diff_from_default": self.env["qa.doc.base"].diff_from_default(work, market),
        }
        return payload

    def _base_payload(self, work):
        markets = [code for code, _label in request.env["qa.doc.base"]._fields["market"].selection]
        return {
            "markets": [self._ser_base_market(work, code) for code in markets],
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/batches/<int:work_id>/base", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def batch_base(self, work_id, **kw):
        """基础料（色素）成分：客户版/海关版各一份，另附模板里那几行。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        return self._base_payload(work)

    @http.route(API + "/batches/<int:work_id>/base", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_base_save(self, work_id, **kw):
        """整份替换某一口径的基础料；rows 传空 = 删掉，回到照模板。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        market = (data.get("market") or "").strip()
        if market not in dict(request.env["qa.doc.base"]._fields["market"].selection):
            raise UserError("适用版本不合法：%s" % market)
        request.env["qa.doc.base"].save_rows(
            work, market, data.get("rows") or [],
            source=(data.get("source") or "manual"),
            note=(data.get("note") or "").strip() or None,
        )
        return self._base_payload(work)

    @http.route(
        API + "/batches/<int:work_id>/base/<string:market>",
        type="http", auth="user", methods=["DELETE"], csrf=False,
    )
    @api
    def batch_base_clear(self, work_id, market, **kw):
        """删掉这一口径的基础料 → 那一份回到照模板。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        request.env["qa.doc.base"].save_rows(work, market, [], source="manual")
        return self._base_payload(work)

    @http.route(
        API + "/batches/<int:work_id>/base/promote",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_base_promote(self, work_id, **kw):
        """把这一单这一口径的基础料存成产品默认值（以后新作业单自动带出）。

        默认值只影响**新建**的作业单；已有的作业单保持自己的快照，不会被改写。
        """
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        market = (data.get("market") or "").strip()
        if market not in dict(request.env["qa.doc.base"]._fields["market"].selection):
            raise UserError("适用版本不合法：%s" % market)
        rec = request.env["qa.doc.base"].find_for(work, market)
        if not rec or not rec.line_ids:
            raise UserError("这一单这一版还没填基础料，先把行填好再存成默认值。")
        rows = [
            {"cn": line.name_cn, "en": line.name_en, "ratio": line.ratio, "cas_no": line.cas_no}
            for line in rec.line_ids.sorted(lambda r: (r.seq, r.id))
        ]
        request.env["qa.doc.base.default"].save_rows(
            work.product_id, market, rows, source=rec.source,
            note="来自作业单 %s（%s）" % (work.name or work.id, rec.note or ""),
        )
        return self._base_payload(work)

    def _save_upload(self, field_name="file", exts=(".png", ".jpg", ".jpeg", ".bmp", ".webp")):
        """把上传的文件落到临时目录，返回路径（调用方负责删）。"""
        upload = request.httprequest.files.get(field_name)
        if not upload:
            raise UserError("请先选一个文件再上传。")
        data = upload.read()
        if not data:
            raise UserError("这个文件是空的。")
        if len(data) > 12 * 1024 * 1024:
            raise UserError("文件太大（%d MB），上限 12 MB。" % (len(data) // (1024 * 1024)))
        name = (upload.filename or "").lower()
        ext = os.path.splitext(name)[1] or (exts[0] if exts else "")
        dirname = os.path.join(odoo_config["data_dir"], "qa_docs", "base_uploads")
        os.makedirs(dirname, exist_ok=True)
        # 文件名必须唯一：Odoo 的 Datetime.now() 微秒是 0，同一秒里连传两张会互相覆盖
        # （CoA 一次要传两张记录表，正好踩中这个坑）
        path = os.path.join(dirname, "%s%s" % (uuid.uuid4().hex, ext))
        with open(path, "wb") as fh:
            fh.write(data)
        digest = hashlib.sha256(data).hexdigest()[:12]
        _logger.info("upload %s: %s -> %s (%d B, sha %s)", field_name,
                     upload.filename, os.path.basename(path), len(data), digest)
        return path, (upload.filename or os.path.basename(path))

    @staticmethod
    def _archive_intake(work, kind, file_name, data, parsed=None, marker=None, attachment=None):
        """把这次导入的原文件与识别结果存进数据库（导入资料），回头能查、能下载。"""
        try:
            request.env["qa.doc.intake"].sudo().archive(
                work, kind, file_name, data, parsed=parsed, marker=marker,
                attachment=attachment)
        except Exception:                                    # noqa: BLE001
            _logger.exception("导入资料没存上：%s", file_name)

    @staticmethod
    def _read_file_bytes(path):
        try:
            with open(path, "rb") as fh:
                return fh.read()
        except OSError:
            return b""

    def _ocr_python(self):
        """外部识别解释器：先看系统参数 qa_docs.ocr_python；没配就自己找一个能用的，
        找到后写回系统参数（看得见、也改得动）。"""
        ICP = request.env["ir.config_parameter"].sudo()
        # Odoo 20 的取值接口是按类型分的（get_str/set_str），没有 get_param
        param = (ICP.get_str("qa_docs.ocr_python") or "").strip()
        if param:
            return param
        candidates = [sys.executable]
        # 本机上装了 PP-OCR 的解释器（工作台那套也在 py313 里），按常见位置试
        for root in (r"D:\python", os.path.expanduser("~")):
            if not os.path.isdir(root):
                continue
            for name in sorted(os.listdir(root), reverse=True):
                exe = os.path.join(root, name, "python.exe")
                if os.path.exists(exe):
                    candidates.append(exe)
        found = ocr_service.pick_interpreter(candidates)
        if found:
            ICP.set_str("qa_docs.ocr_python", found)
            return found
        return sys.executable

    @http.route(API + "/batches/<int:work_id>/base/enrich", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_base_enrich(self, work_id, **kw):
        """给前端的行补英文名/CAS（只算不存）。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        got = self._enrich_base_rows({"rows": data.get("rows") or []})
        return got

    @http.route(
        API + "/batches/<int:work_id>/base/ocr",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_base_ocr(self, work_id, **kw):
        """一张基础料（色素）截图/照片 → 几行「名字 + 百分比」。只认、不存，人看过再存。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        path, _name = self._save_upload()
        try:
            got = ocr_service.read_base_any(path, self._ocr_python())
        except ValueError as exc:
            self._archive_intake(work, "base", _name, self._read_file_bytes(path),
                                 marker="识别失败：%s" % str(exc).splitlines()[0][:120])
            raise UserError("这张图没认成：%s" % exc) from exc
        finally:
            try:
                with open(path, "rb") as fh:
                    _raw_img = fh.read()
            except OSError:
                _raw_img = b""
            try:
                os.remove(path)
            except OSError:
                pass
        got = self._enrich_base_rows(got)
        self._archive_intake(work, "base", _name, _raw_img,
                             parsed=got, marker="识别（未落库）")
        return got
        # 图上只认得出「中文名 + 百分比」；英文名和 CAS 用库里的成分资料补（对不上就留空，让人补）

    @staticmethod
    def _enrich_base_rows(got):
        """认出来的中文名 → 到成分库/配方里找英文名与 CAS 号补上。"""
        rows = (got or {}).get("rows") or []
        # 基础料（色素）的英文名/CAS 主要在已存的基础料行里（qa.doc.base.line /
        # qa.doc.base.default.line）；再加成分库、配方行兜底
        # (模型, 中文名字段)：配方行的中文名在 material_name_cn，不是 name_cn
        sources = (
            (request.env["qa.doc.base.line"], "name_cn"),
            (request.env["qa.doc.base.default.line"], "name_cn"),
            (request.env["qa.doc.additive"], "name_cn"),
            (request.env["qa.doc.ingredient"], "material_name_cn"),
        )
        miss = 0
        for row in rows:
            cn = (row.get("cn") or "").strip()
            if not cn:
                continue
            if row.get("en") and row.get("cas"):
                continue
            rec = None
            for model, field in sources:
                if field not in model._fields:
                    continue
                rec = model.search([(field, "=ilike", cn)], limit=1)
                if rec:
                    break
            if rec:
                en_field = "name_en" if "name_en" in rec._fields else "material_name_en"
                row["en"] = row.get("en") or (rec[en_field] or "") if en_field in rec._fields else row.get("en")
                row["cas"] = row.get("cas") or (rec.cas_no or "")
            if not row.get("en") and not row.get("cas"):
                miss += 1
        if miss:
            got["note"] = ((got.get("note") or "").strip()
                           + ("；" if got.get("note") else "")
                           + "有 %d 个名字库里没对上（英文名/CAS 空着，手填或换张更清楚的图）" % miss)
        return got

    @http.route(
        API + "/batches/<int:work_id>/base/excel",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_base_excel(self, work_id, **kw):
        """一份基础料 Excel（色素/组成表）→ 几行。只读、不存。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        path, _name = self._save_upload(exts=(".xlsx", ".xlsm"))
        try:
            rows, note = ocr_service.parse_base_sheet(path)
        except ValueError as exc:
            self._archive_intake(work, "base", _name, self._read_file_bytes(path),
                                 marker="识别失败：%s" % str(exc).splitlines()[0][:120])
            raise UserError("这个 Excel 没读成：%s" % exc) from exc
        finally:
            try:
                with open(path, "rb") as fh:
                    _raw_xlsx = fh.read()
            except OSError:
                _raw_xlsx = b""
            try:
                os.remove(path)
            except OSError:
                pass
        self._archive_intake(work, "base", _name, _raw_xlsx,
                             parsed={"rows": rows, "note": note},
                             marker="识别（未落库）")
        return {"rows": rows, "note": note, "blocks": len(rows)}

    # ---- ② PCT ---------------------------------------------------------- #
    @staticmethod
    def _ser_pct_line(line):
        return {
            "id": line.id,
            "seq": line.seq,
            "is_base": bool(line.is_base),
            "name_cn": s(line.name_cn),
            "name_en": s(line.name_en),
            "ratio": line.ratio,
            "cas_no": s(line.cas_no),
        }

    def _ser_pct(self, rec, with_lines=False):
        payload = {
            "id": rec.id,
            "name": s(rec.name),
            "market": rec.market,
            "market_label": selection(rec, "market"),
            "state": rec.state,
            "state_label": selection(rec, "state"),
            "formula": m2o(rec.formula_id),
            "template": {
                "id": rec.template_id.id if rec.template_id else None,
                "name": s(rec.template_id.name),
                "version": s(rec.template_id.version),
                "text": s(rec.template_text),
            },
            "ident": {
                "product": s(rec.product_text),
                "flavor": s(rec.flavor_name),
                "diameter": s(rec.particle_size),
                "weight": s(rec.unit_weight),
            },
            "doc_code": s(rec.doc_code),
            "base_text": s(rec.base_text),
            "totals": {
                "base_n": rec.base_n,
                "base_total": rec.base_total,
                "flavor_total": rec.flavor_total,
                "grand_total": rec.grand_total,
                "rows": rec.row_count,
            },
            "warnings": [w for w in (rec.warning_text or "").splitlines() if w.strip()],
            "run_at": dt(rec.run_at),
            "operator": m2o(rec.operator_id),
            "file": {
                "name": s(rec.file_name),
                "size": rec.file_size,
                "sha256": s(rec.file_sha256),
                "path": s(rec.file_path),
            }
            if rec.file_name
            else None,
        }
        if with_lines:
            payload["lines"] = [self._ser_pct_line(r) for r in rec.line_ids.sorted(lambda r: (r.seq, r.id))]
        return payload

    @http.route(API + "/batches/<int:work_id>/pct", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_pct_run(self, work_id, **kw):
        """按版本填 PCT：库里的配方成分 → 两份固定版式 → 文件进附件并登记产物。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        market = (data.get("market") or "").strip()
        # 色素成分（基础料）必须两版都填过才让出 PCT/进下一步
        Base = request.env["qa.doc.base"]
        missing_base = [m for m in ("customer", "customs")
                        if not Base.find_for(work, m).line_ids]
        if missing_base:
            raise UserError(
                "「色素成分」还没填（%s）：先在第①步点「色素成分填写」把基础料那几行填上，"
                "两版都填了才出 PCT。"
                % "、".join("客户版" if m == "customer" else "海关版" for m in missing_base)
            )
        recs = []
        Pct = request.env["qa.doc.pct"]
        if market:
            if market not in dict(Pct._fields["market"].selection):
                raise UserError("PCT 版本不合法：%s" % market)
            recs.append(Pct.run_for_work(work, market))
        else:
            # 不指定就两版都填：客户版、海关版各一份，缺哪版配方会说清楚缺哪版
            for code, _label in Pct._fields["market"].selection:
                recs.append(Pct.run_for_work(work, code))
        return {
            "pcts": [self._ser_pct(rec, with_lines=True) for rec in recs],
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/pct/<int:pct_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def pct_detail(self, pct_id, **kw):
        rec = request.env["qa.doc.pct"].browse(pct_id).exists()
        if not rec:
            raise UserError("这份 PCT 不存在或无权访问。")
        return self._ser_pct(rec, with_lines=True)

    @http.route(API + "/pct/<int:pct_id>/export", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def pct_export(self, pct_id, **kw):
        """按库里存的成分行重新填一份，前端解 base64 直接下载。"""
        rec = request.env["qa.doc.pct"].browse(pct_id).exists()
        if not rec:
            raise UserError("这份 PCT 不存在或无权访问。")
        file_name, payload = rec.export_bytes()
        return {
            "file_name": file_name,
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "content_base64": base64.b64encode(payload).decode("ascii"),
        }

    # ---- 前端引导（公开） ------------------------------------------------ #
    @http.route(API + "/bootstrap", type="http", auth="public", csrf=False, save_session=False)
    @api
    def bootstrap(self, **kw):
        return {
            "db": request.db,
            "app": "资料部工作台",
            "module_version": "20.0.1.202.0",
            "uid": request.session.uid or None,
            "logged_in": bool(request.session.uid),
        }

    # ---- 前端页面壳 ------------------------------------------------------ #
    @http.route(["/qa/docs", "/qa/docs/<path:subpath>"], type="http", auth="public", csrf=False)
    def docs_spa(self, subpath=None, **kw):
        # 前端已改为 Odoo 原生视图（架构文档 §9），旧 Vue 页面只做跳转
        if request.session.uid:
            action_id = request.env.ref("qa_docs.action_qa_doc_batch").id
            return request.redirect("/web#action=%d&model=qa.doc.batch&view_type=list" % action_id, 303)
        return request.redirect("/web/login?redirect=/web", 303)

    def _docs_spa_legacy(self, subpath=None, **kw):
        index = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "static", "docs-web", "index.html",
        )
        if not index or not os.path.exists(index):
            return request.make_response(
                "<meta charset='utf-8'><h2>资料部前端尚未构建</h2>"
                "<p>请先构建 web/docs-web 并把产物放进 qa_docs/static/docs-web/。</p>",
                headers=[("Content-Type", "text/html; charset=utf-8")],
                status=200,
            )
        with open(index, "rb") as fh:
            payload = fh.read()
        return request.make_response(payload, headers=[("Content-Type", "text/html; charset=utf-8")])
