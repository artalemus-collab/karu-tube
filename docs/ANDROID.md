# The Android app

Java with no libraries, for Android 11 and newer. You need the Android SDK (platform 35) and Java 17.

Tell it where the SDK and your server are, in `android/local.properties`:

```properties
sdk.dir=/home/you/Android/Sdk
karu.url=https://your-server.example:8720
```

Then build:

```bash
cd android
./gradlew :tube:assembleRelease
```

The server offers the finished app at `/tube/app/karu-tube.apk`, and phones that have it are told when you build a newer one.

## Without installing anything

GitHub can build it for you. Fork this project, open **Actions** and turn them on, and add a variable named `KARU_URL` with your
server's address (Settings, Secrets and variables, Actions, Variables). Then **Android app**, **Run workflow**. When it's
done, open the run: `karu-tube-apk` is under "Artifacts". It's signed with a throwaway key, so it's for trying. An update needs your own
key, below.

## Your own signing key

Without one, the app is signed with this computer's debug key, which is fine for trying. To give the app to people, make a
key once and keep a copy: updates only install when signed with the same key.

```bash
mkdir -p ~/android
keytool -genkeypair -v -keystore ~/android/karu.keystore -alias karu -keyalg RSA -keysize 4096 -validity 10000
(umask 077; echo 'password=YOUR PASSWORD' > ~/android/keystore.properties)
```
