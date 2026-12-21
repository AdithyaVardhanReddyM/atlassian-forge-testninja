import { Composition } from "remotion";
import { TestNinjaLockup } from "./TestNinjaLockup";

// 24fps: Gather Lockup cuts between held poses measured at 24fps.
export const Root = () => (
  <Composition id="TestNinjaLockup" component={TestNinjaLockup} durationInFrames={108} fps={24} width={2880} height={1620} />
);
