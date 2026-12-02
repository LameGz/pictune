import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
process.chdir(root);
const win = process.platform === "win32";
function run(cmd, args, cwd = root) {
  const r = spawnSync(cmd, args, { cwd, stdio: "inherit", shell: win && cmd.endsWith(".bat") });
  if (r.error) throw r.error;
  if (r.status !== 0) process.exit(r.status || 1);
}
if (process.argv.includes("--apk")) {
  run(win ? "gradlew.bat" : "./gradlew", ["assembleDebug"], path.join(root, "android"));
} else {
  const cli = "node_modules/@capacitor/cli/bin/capacitor";
  if (!fs.existsSync("android")) run(process.execPath, [cli, "add", "android"]);
  run(process.execPath, [cli, "sync", "android"]);
  const java = "android/app/src/main/java/com/pictune/studio";
  for (const name of ["MainActivity.java", "PhotoExport.java", "CameraFolderPicker.java"]) {
    const target = path.join(java, name),
      data = fs.readFileSync(path.join("native", name));
    if (!fs.existsSync(target) || !fs.readFileSync(target).equals(data)) fs.writeFileSync(target, data);
  }
  const res = "android/app/src/main/res";
  const icon = fs.readFileSync("../dist_mobile/icon-512.png");
  for (const dir of fs.readdirSync(res).filter(name => /^mipmap-.*dpi$/.test(name))) {
    for (const file of ["ic_launcher.png", "ic_launcher_round.png", "ic_launcher_foreground.png"]) {
      const target = path.join(res, dir, file);
      if (!fs.existsSync(target) || !fs.readFileSync(target).equals(icon)) fs.writeFileSync(target, icon);
    }
  }
  const manifest = "android/app/src/main/AndroidManifest.xml",
    xml = fs.readFileSync(manifest, "utf8");
  if (!xml.includes("android:usesCleartextTraffic="))
    fs.writeFileSync(
      manifest,
      xml.replace("<application", '<application android:usesCleartextTraffic="true"'),
    );
}
