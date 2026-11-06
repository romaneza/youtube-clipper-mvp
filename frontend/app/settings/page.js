"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

const PRESETS = [
  { id: "podcast", name: "Podcast / Interview", description: "Untuk percakapan dan podcast." },
  { id: "talking-head", name: "Talking Head", description: "Untuk video presenter atau edukasi." },
  { id: "gaming", name: "Gaming", description: "Untuk gameplay dengan facecam." },
  { id: "gaming-full", name: "Gaming Full", description: "Fokus pada area gameplay." },
  { id: "custom", name: "Custom", description: "Atur preferensi sendiri." },
];

export default function SettingsPage() {
  const router = useRouter();
  const [preset, setPreset] = useState("podcast");
  const [clipCount, setClipCount] = useState("5");
  const [duration, setDuration] = useState("30-45");
  const [output, setOutput] = useState("smart-crop");
  const [reframe, setReframe] = useState("auto-speaker");
  const [message, setMessage] = useState("");

  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem("menoclipper_settings") || "{}");
      if (saved.preset) setPreset(saved.preset);
      if (saved.clipCount) setClipCount(String(saved.clipCount));
      if (saved.duration) setDuration(saved.duration);
      if (saved.output) setOutput(saved.output);
      if (saved.reframe) setReframe(saved.reframe);
    } catch (error) {
      console.error("Gagal membaca pengaturan:", error);
    }
  }, []);

  function saveSettings() {
    const settings = { preset, clipCount, duration, output, reframe };
    localStorage.setItem("menoclipper_settings", JSON.stringify(settings));
    setMessage("Pengaturan berhasil disimpan.");
  }

  return (
    <main className="appShell">
      <header className="topBar">
        <button className="secondary" onClick={() => router.push("/")}>
          ← Back
        </button>
        <div className="brand">
          <span className="brandMark">M</span>
          <span>MenoClipper</span>
          <span className="versionTag">Settings</span>
        </div>
        <button className="primary" onClick={saveSettings}>Save Preset</button>
      </header>

      <section className="settingsPage">
        <div className="settingsIntro">
          <p className="eyebrow">PREFERENCES</p>
          <h1>Preset Settings</h1>
          <p>Atur preset dan format video untuk proyek berikutnya.</p>
        </div>

        <section className="settingsSection">
          <h2>Editing Preset</h2>
          <div className="settingsPresetGrid">
            {PRESETS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`settingsPreset ${preset === item.id ? "active" : ""}`}
                onClick={() => setPreset(item.id)}
              >
                <span className="settingsPresetTitle">{item.name}</span>
                <span className="settingsPresetDescription">{item.description}</span>
                <span className="settingsRadio">{preset === item.id ? "●" : "○"}</span>
              </button>
            ))}
          </div>
        </section>

        <section className="settingsSection">
          <h2>Clip Generation</h2>
          <div className="settingsGrid">
            <label className="settingField">
              <span>Number of Clips</span>
              <select value={clipCount} onChange={(e) => setClipCount(e.target.value)}>
                {["3", "5", "10", "15", "20"].map((n) => (
                  <option key={n} value={n}>{n} clips</option>
                ))}
              </select>
            </label>

            <label className="settingField">
              <span>Target Duration</span>
              <select value={duration} onChange={(e) => setDuration(e.target.value)}>
                <option value="20-30">20–30 seconds</option>
                <option value="30-45">30–45 seconds</option>
                <option value="40-60">40–60 seconds</option>
                <option value="60-80">60–80 seconds</option>
                <option value="custom">Custom</option>
              </select>
            </label>
          </div>
        </section>

        <section className="settingsSection">
          <h2>Vertical Video Output</h2>
          <label className="settingField">
            <span>Output Mode</span>
            <select value={output} onChange={(e) => setOutput(e.target.value)}>
              <option value="smart-crop">9:16 Smart Crop</option>
              <option value="blur-background">9:16 Background Blur</option>
              <option value="smart-reframe">9:16 Smart Reframe</option>
            </select>
          </label>

          <label className="settingField">
            <span>Reframe Strategy</span>
            <select value={reframe} onChange={(e) => setReframe(e.target.value)}>
              <option value="auto-speaker">Auto Speaker</option>
              <option value="two-speaker">2 Speaker Split</option>
              <option value="keep-both">Keep Both Speakers</option>
              <option value="center">Center / Basic</option>
              <option value="custom-regions">Custom Regions</option>
            </select>
          </label>
          <p className="settingsHint">
            Pengaturan ini disimpan untuk preferensi aplikasi. Penerapan mode crop dan reframe ke hasil render akan dihubungkan pada tahap berikutnya.
          </p>
        </section>

        {message && <p className="settingsSaved">{message}</p>}

        <footer className="settingsFooter">
          <button className="secondary" onClick={() => router.push("/")}>Cancel</button>
          <button className="primary" onClick={() => { saveSettings(); router.push("/"); }}>OK</button>
        </footer>
      </section>
    </main>
  );
}
