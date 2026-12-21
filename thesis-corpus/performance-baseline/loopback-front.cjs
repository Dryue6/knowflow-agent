/* Limit the test frontend to loopback without modifying pinned product sources. */
const proto=require("node:net").Server.prototype;
const listen=proto.listen;
proto.listen=function(...args) {
  if (args[0] === Number(process.env.PORT || 3000) && args[1] === "0.0.0.0") args[1]="127.0.0.1";
  return listen.apply(this,args);
};
