// Chrome test version: no Firebase, no notifications (they only work in the Android app).

Future<void> setUp(void Function() onAlert) async {}

Future<bool> requestPermission() async => false;

Future<bool> allowed() async => false;

Future<String?> token() async => null;

Stream<String> tokenRefresh() => const Stream.empty();
