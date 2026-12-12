import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
process.chdir(root);
const win = process.platform === "win32";
function run(cmd, args, cwd = root) {
  const r = spawnSync(cmd, args, { cwd, stdio: "inherit" });
  if (r.error) throw r.error;
  if (r.status !== 0) process.exit(r.status || 1);
}
if (process.argv.includes("--apk")) {
  const project = path.join(root, "android");
  if (win) run(process.env.ComSpec || "cmd.exe", ["/d", "/c", ".\\gradlew.bat", "assembleDebug"], project);
  else run("./gradlew", ["assembleDebug"], project);
} else {
  const cli = "node_modules/@capacitor/cli/bin/capacitor";
  if (!fs.existsSync("android")) run(process.execPath, [cli, "add", "android"]);
  run(process.execPath, [cli, "sync", "android"]);
  const java = "android/app/src/main/java/com/pictune/studio";
  for (const name of ["MainActivity.java", "PhotoExport.java", "MotionMuxer.java", "CameraFolderPicker.java",
    "NikonPtpWifi.java", "NikonPtpUsb.java", "PtpUsbMedia.java", "Z30Slots.java"]) {
    const target = path.join(java, name),
      data = fs.readFileSync(path.join("native", name));
    if (!fs.existsSync(target) || !fs.readFileSync(target).equals(data)) fs.writeFileSync(target, data);
  }
  const res = "android/app/src/main/res";
  fs.mkdirSync(path.join(res, "xml"), { recursive: true });
  const usbFilter = path.join(res, "xml", "usb_device_filter.xml");
  const usbData = fs.readFileSync("native/usb_device_filter.xml");
  if (!fs.existsSync(usbFilter) || !fs.readFileSync(usbFilter).equals(usbData)) fs.writeFileSync(usbFilter, usbData);
  const icon = fs.readFileSync("../dist_mobile/icon-512.png");
  for (const dir of fs.readdirSync(res).filter(name => /^mipmap-.*dpi$/.test(name))) {
    for (const file of ["ic_launcher.png", "ic_launcher_round.png", "ic_launcher_foreground.png"]) {
      const target = path.join(res, dir, file);
      if (!fs.existsSync(target) || !fs.readFileSync(target).equals(icon)) fs.writeFileSync(target, icon);
    }
  }
  const manifest = "android/app/src/main/AndroidManifest.xml";
  const before = fs.readFileSync(manifest, "utf8");
  let xml = before;
  if (!xml.includes("android:usesCleartextTraffic="))
    xml = xml.replace("<application", '<application android:usesCleartextTraffic="true"');
  if (!xml.includes('"android.hardware.usb.host"'))
    xml = xml.replace("<application", '<uses-feature android:name="android.hardware.usb.host" android:required="false" />\n    <application');
  if (!xml.includes('android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED"')) {
    xml = xml.replace("</activity>",
      '    <intent-filter>\n' +
      '                <action android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED" />\n' +
      '            </intent-filter>\n' +
      '            <meta-data android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED" android:resource="@xml/usb_device_filter" />\n' +
      '        </activity>');
  }
  for (const permission of ["INTERNET", "ACCESS_NETWORK_STATE", "ACCESS_WIFI_STATE", "CHANGE_WIFI_STATE"]) {
    const name = "android.permission." + permission;
    if (!xml.includes('"' + name + '"'))
      xml = xml.replace("</manifest>", '    <uses-permission android:name="' + name + '" />\n</manifest>');
  }
  if (before !== xml) fs.writeFileSync(manifest, xml, "utf8");
}
