# Ninja Tasks (mobile) — the app TestNinja tests on cloud phones

An Expo (React Native) task list used as the "app under test" for TestNinja's mobile testing. It
has the gestures phone users expect, so the tester has to use them:

| Behaviour | How |
|---|---|
| Add a task | Type in **New task**, tap **Add** |
| Complete a task | Tap the circle; "N tasks left" goes down |
| Delete a task | Swipe the task left, tap **Delete** |
| Refresh | Pull the list down; the header says "Updated just now" |
| More actions | Long-press a task: **Edit**, **Duplicate** (adds "… (copy)"), **Delete** |

Every control has an accessibility label, and Delete is also an accessibility action on each task.

Builds for TestNinja: `.github/workflows/testninja.yml` builds the Android APK and the iPhone
simulator app for every pull request and sends them with `.github/testninja-upload.sh` (the same
script as the TestNinja Bitbucket Pipe). Locally:

```bash
npm install
npx expo prebuild -p ios && cd ios && xcodebuild -workspace NinjaTasks.xcworkspace -scheme NinjaTasks \
  -configuration Release -sdk iphonesimulator -derivedDataPath ../build CODE_SIGNING_ALLOWED=NO
```
