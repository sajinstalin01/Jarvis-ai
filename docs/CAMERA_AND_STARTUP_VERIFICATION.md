# Camera preview and Windows Hello startup verification

These are separate features. The webcam is for live preview only. Windows, not JARVIS or the webcam preview, verifies the signed-in Windows account.

## Camera preview

1. Open **Settings → All Settings & Features → Camera preview**.
2. Select a camera, then click **Start preview**. Click **Stop** or close the window to release it.
3. If no cameras appear, plug one in and reopen the preview, or check Windows **Privacy & security → Camera** for desktop-app camera access. If a camera is busy, close the app currently using it.

The preview does not open a microphone, write snapshots or recordings, use the network, or perform recognition. It requires a working Qt Multimedia camera backend.

## Enable verification on Windows 11

1. Configure **Windows Hello** for your current Windows account in **Windows Settings → Accounts → Sign-in options**. For face verification, the computer needs a Windows Hello-compatible camera. A working preview from an ordinary RGB webcam does not mean it supports Windows Hello Face.
2. In JARVIS open **Settings → All Settings & Features → Windows Hello startup verification**. Choose Yes and complete the Windows prompt once; JARVIS only saves the enabled setting after Windows verifies you.
3. Relaunch JARVIS. Select **Verify with Windows Hello** at the startup prompt. Canceling, failing, or timing out leaves the dashboard unopened. Voice commands and remote access do not start until verification succeeds.
4. To turn the setting off, use the same Windows Hello startup verification option in an open JARVIS session.

Windows controls which verification methods it offers. It may allow face, fingerprint or PIN; JARVIS gets a verification result, not the face image, PIN, or which method was used. This is an optional local launch check, not encryption or a replacement for locking and securing your Windows account.

If you lose access to your Hello methods, repair them in Windows Settings. The launch preference is a Windows-user-local setting at `%LOCALAPPDATA%\RolexKey\JARVIS\startup-verification.json`; under your own signed-in Windows account you can restore the default off state by removing that preference file. This does not change your Windows Hello enrollment or delete other JARVIS settings.

References: [Microsoft Windows Hello](https://learn.microsoft.com/en-us/windows/apps/develop/security/windows-hello) · [Windows Hello verification in desktop apps](https://learn.microsoft.com/en-us/windows/win32/api/userconsentverifierinterop/nf-userconsentverifierinterop-iuserconsentverifierinterop-requestverificationforwindowasync) · [Qt camera preview](https://doc.qt.io/qt-6/cameraoverview.html)
