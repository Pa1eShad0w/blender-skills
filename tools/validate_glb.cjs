/* Optional independent check. npm install --prefix work/validator --ignore-scripts gltf-validator@2.0.0-dev.3.10 */
const fs = require("node:fs");
const validator = require("../work/validator/node_modules/gltf-validator");
async function main(files) {
  if (!files.length) throw Error("Pass one or more .glb paths");
  for (const file of files) {
    const report = await validator.validateBytes(new Uint8Array(fs.readFileSync(file)), {
      uri: file, maxIssues: 0
    });
    const {numErrors, numWarnings, numInfos, messages} = report.issues;
    console.log(JSON.stringify({file, numErrors, numWarnings, numInfos,
      findings: messages.filter(m => m.severity <= 1).slice(0, 5)}));
    if (numErrors) process.exitCode = 1;
  }
}
main(process.argv.slice(2)).catch(e => {console.error(e); process.exitCode = 1;});
