const net = require("node:net");
const dgram = require("node:dgram");
net.Server.prototype.listen = function () { throw new Error("Network listeners are prohibited in offline tests"); };
dgram.Socket.prototype.bind = function () { throw new Error("Network listeners are prohibited in offline tests"); };
