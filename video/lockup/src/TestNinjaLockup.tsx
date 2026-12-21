import { AbsoluteFill, interpolate, staticFile, useCurrentFrame } from "remotion";
import { GatherLockup } from "@/components/snap-cn/gather-lockup";

// Brand: #FFB347 / #FF7F22 / #F94E1C / #D42B16, plus black, grey and white.
const BLOBS = [
  { c: "#FF7F22", x: 22, y: 30, r: 46, dx: 7, dy: 5, p: 0 },
  { c: "#F94E1C", x: 78, y: 24, r: 50, dx: -6, dy: 7, p: 1.7 },
  { c: "#FFB347", x: 64, y: 82, r: 40, dx: 5, dy: -6, p: 3.1 },
  { c: "#D42B16", x: 14, y: 86, r: 44, dx: 6, dy: -4, p: 4.4 },
  { c: "#FF7F22", x: 50, y: 52, r: 30, dx: -4, dy: 4, p: 2.3 },
];

/** A slow mesh gradient of the brand oranges with a fine grain and a soft vignette. */
const Mesh: React.FC = () => {
  const f = useCurrentFrame();
  const t = f / 24;
  const layers = BLOBS.map(({ c, x, y, r, dx, dy, p }) => {
    const cx = x + dx * Math.sin(t * 0.55 + p);
    const cy = y + dy * Math.cos(t * 0.45 + p);
    return `radial-gradient(circle at ${cx}% ${cy}%, ${c} 0%, ${c}00 ${r}%)`;
  });
  return (
    <AbsoluteFill style={{ background: "#3a1007" }}>
      <AbsoluteFill style={{ backgroundImage: layers.join(","), filter: "blur(40px)", transform: "scale(1.08)" }} />
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 50% 50%, rgba(0,0,0,0) 45%, rgba(20,4,0,0.45) 100%)" }} />
      <svg width="100%" height="100%" style={{ position: "absolute", inset: 0, opacity: 0.12, mixBlendMode: "overlay" }}>
        <filter id="grain"><feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed={f % 6} /></filter>
        <rect width="100%" height="100%" filter="url(#grain)" />
      </svg>
    </AbsoluteFill>
  );
};

const IMAGES = Array.from({ length: 15 }, (_, i) => staticFile(`pics/p${String(i).padStart(2, "0")}.png`));
const CAPTIONS = ["Live browser", "Android and iPhone", "Rovo agent", "Blast radius", "Results in Jira", "Approve on the PR", "Failure analysis"];

export const TestNinjaLockup: React.FC = () => {
  const f = useCurrentFrame();
  // The scene settles on its lockup at frame 33; the line fades in under it after.
  const tag = interpolate(f, [40, 52], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill>
      <Mesh />
      {/* nudged right: the scene centres its lockup by letter count, and "TestNinja" sits 43 px left of centre */}
      <AbsoluteFill style={{ transform: "translateX(43px)" }}>
      <GatherLockup
        backdrop="transparent"
        mode="dark"
        theme={{ foreground: "#ffffff", primary: "#ffffff" }}
        lines={[["Test"], ["where", "your"], ["team", "works"]]}
        images={IMAGES}
        captions={CAPTIONS}
        wordmark="TestNinja"
        markSrc={staticFile("testninja-icon.svg")}
        fitTile
        wordmarkColor="#ffffff"
      />
      </AbsoluteFill>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
        <div
          style={{
            marginTop: 300,
            opacity: tag,
            transform: `translateY(${(1 - tag) * 18}px)`,
            color: "rgba(255,255,255,0.86)",
            fontFamily: "Inter Tight, Inter, sans-serif",
            fontWeight: 500,
            fontSize: 46,
            letterSpacing: "-0.01em",
          }}
        >
          Every pull request, tested where your team works
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
