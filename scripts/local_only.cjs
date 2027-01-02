// Keeps everything the JARVIS window's server opens on this PC only.
// Vite tries its port on every network to see if it is free. That alone makes
// Windows Firewall ask whether other devices may reach Node.js.
// start_jarvis.bat loads this file through NODE_OPTIONS.
"use strict";

const net = require("node:net");

const LOCAL = "127.0.0.1";
const EVERYWHERE = new Set(["", "0.0.0.0", "::", "0000:0000:0000:0000:0000:0000:0000:0000"]);
const isEverywhere = (host) => host === undefined || host === null || EVERYWHERE.has(host);
const isPort = (value) => typeof value === "number" || (typeof value === "string" && /^\d+$/.test(value));

const listen = net.Server.prototype.listen;

net.Server.prototype.listen = function (...args) {
  const first = args[0];
  if (isPort(first)) {
    // listen(port, host, ...) or listen(port, ...)
    if (typeof args[1] === "string") args[1] = isEverywhere(args[1]) ? LOCAL : args[1];
    else if (args[1] === undefined || args[1] === null) args[1] = LOCAL;
    else args.splice(1, 0, LOCAL);
  } else if (first === undefined || first === null || typeof first === "function") {
    // listen() and listen(callback) pick a free port.
    args = [0, LOCAL, ...args.filter((value) => typeof value === "function")];
  } else if (typeof first === "object" && isPort(first.port) && isEverywhere(first.host)) {
    args[0] = { ...first, host: LOCAL, ipv6Only: false };
  }
  return listen.apply(this, args);
};
