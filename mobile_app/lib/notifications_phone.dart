// Notifications for the Android app: Firebase push + showing alerts while the app is open.
// Never compiled for Chrome (see the import in main.dart), so Firebase can't break web testing.
// getToken works with the server's FCM HTTP v1 sender; the newer FID API is not needed.
// ignore_for_file: deprecated_member_use

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

const channel = AndroidNotificationChannel(
  'signals', // must match channel_id in app/push.py on the server
  'Trading signals',
  description: 'Heads-up and trade signals for GBP/USD',
  importance: Importance.max,
);
final localNotifications = FlutterLocalNotificationsPlugin();

Future<void> setUp(void Function() onAlert) async {
  await Firebase.initializeApp(); // reads android/app/google-services.json
  FirebaseMessaging.onBackgroundMessage(_onBackgroundMessage);

  await localNotifications.initialize(
    settings: const InitializationSettings(
      android: AndroidInitializationSettings('@mipmap/ic_launcher'),
    ),
  );
  await localNotifications
      .resolvePlatformSpecificImplementation<
        AndroidFlutterLocalNotificationsPlugin
      >()
      ?.createNotificationChannel(channel);

  // Android only shows a notification by itself when the app is closed.
  // When the app is open, show it ourselves.
  FirebaseMessaging.onMessage.listen((m) {
    final title = m.notification?.title ?? m.data['title'];
    final body = m.notification?.body ?? m.data['body'];
    localNotifications.show(
      id: DateTime.now().millisecondsSinceEpoch ~/ 1000 % 100000,
      title: title,
      body: body,
      notificationDetails: NotificationDetails(
        android: AndroidNotificationDetails(
          channel.id,
          channel.name,
          channelDescription: channel.description,
          importance: Importance.max,
          priority: Priority.high,
          styleInformation: BigTextStyleInformation(body ?? ''),
        ),
      ),
    );
    onAlert(); // reload the screen
  });
}

/// Runs when a notification arrives while the app is closed.
/// Android shows it by itself, so there is nothing to do here.
@pragma('vm:entry-point')
Future<void> _onBackgroundMessage(RemoteMessage message) async {
  await Firebase.initializeApp();
}

Future<bool> requestPermission() async {
  final perm = await FirebaseMessaging.instance.requestPermission();
  return perm.authorizationStatus != AuthorizationStatus.denied;
}

Future<bool> allowed() async {
  final perm = await FirebaseMessaging.instance.getNotificationSettings();
  return perm.authorizationStatus == AuthorizationStatus.authorized ||
      perm.authorizationStatus == AuthorizationStatus.provisional;
}

Future<String?> token() => FirebaseMessaging.instance.getToken();

Stream<String> tokenRefresh() => FirebaseMessaging.instance.onTokenRefresh;
