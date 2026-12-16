const fs = require("fs");

const apiUrl = (process.env.API_BASE_URL || "").trim().replace(/\/+$/, "");
const content = `window.APP_CONFIG = {\n  API_BASE_URL: ${JSON.stringify(apiUrl)},\n};\n`;

fs.writeFileSync("config.js", content, "utf8");
console.log("Generated config.js with API_BASE_URL:", apiUrl || "(same-origin)");
