// GBP/USD Signals: phone app for Daniel's signals website.
// Shows the current signal and live price, and gets a phone notification
// for every 👀 heads-up and 🚨 signal the server finds.

import 'dart:async';
import 'dart:convert';

import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'chart.dart';

/// Your website. Change it here or on the login screen.
const defaultServer = 'http://62.238.62.136:8000';

const channel = AndroidNotificationChannel(
  'signals', // must match channel_id in app/push.py on the server
  'Trading signals',
  description: 'Heads-up and trade signals for GBP/USD',
  importance: Importance.max,
);
final localNotifications = FlutterLocalNotificationsPlugin();

Future<void> _setUpNotifications() async {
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
    Api.instance.onNewAlert.add(null); // reload the screen
  });
}

/// Runs when a notification arrives while the app is closed.
/// Android shows it by itself, so there is nothing to do here.
@pragma('vm:entry-point')
Future<void> _onBackgroundMessage(RemoteMessage message) async {
  await Firebase.initializeApp();
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // Notifications only exist in the Android app. In Chrome (flutter run -d chrome)
  // the app runs without them, so you can test the screens and the chart.
  if (!kIsWeb) await _setUpNotifications();

  await Api.instance.load();
  runApp(const SignalsApp());
}

// ---------------------------------------------------------------- server

class LoggedOut implements Exception {}

class Api {
  static final instance = Api();
  String server = defaultServer;
  String? token;
  final onNewAlert = StreamController<void>.broadcast();
  StreamSubscription? _tokenWatch;

  Future<void> load() async {
    final p = await SharedPreferences.getInstance();
    server = p.getString('server') ?? defaultServer;
    token = p.getString('token');
  }

  Map<String, String> get _headers => {
    'Content-Type': 'application/json',
    if (token != null) 'Authorization': 'Bearer $token',
  };

  Uri _u(String path) => Uri.parse('$server$path');

  Future<dynamic> _check(http.Response r) async {
    if (r.statusCode == 401) {
      await logout();
      throw LoggedOut();
    }
    final js = r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    if (r.statusCode >= 400) {
      throw Exception(
        js is Map && js['detail'] != null
            ? js['detail']
            : 'Error ${r.statusCode}',
      );
    }
    return js;
  }

  Future<void> login(String srv, String user, String pass) async {
    server = srv.trim().replaceAll(RegExp(r'/+$'), '');
    final r = await http
        .post(
          _u('/api/login'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'username': user, 'password': pass}),
        )
        .timeout(const Duration(seconds: 20));
    if (r.statusCode == 401) throw Exception('Wrong username or password');
    final js = await _check(r);
    token = js['token'];
    final p = await SharedPreferences.getInstance();
    await p.setString('server', server);
    await p.setString('token', token!);
  }

  Future<void> logout() async {
    token = null;
    final p = await SharedPreferences.getInstance();
    await p.remove('token');
  }

  Future<Map<String, dynamic>> state() async => await _check(
    await http
        .get(_u('/api/state'), headers: _headers)
        .timeout(const Duration(seconds: 20)),
  );

  Future<Map<String, dynamic>> refresh() async => await _check(
    await http
        .post(_u('/api/refresh'), headers: _headers)
        .timeout(const Duration(seconds: 90)),
  );

  Future<Map<String, dynamic>> chart(String tf) async => await _check(
    await http
        .get(_u('/api/chart?tf=$tf'), headers: _headers)
        .timeout(const Duration(seconds: 20)),
  );

  Future<Map<String, dynamic>> pushStatus() async => await _check(
    await http
        .get(_u('/api/push-status'), headers: _headers)
        .timeout(const Duration(seconds: 20)),
  );

  /// Live prices pushed by the server: (price, unix seconds, true when tick-by-tick).
  final ticks = StreamController<(double, double, bool)>.broadcast();
  bool _streaming = false;
  http.Client? _streamClient;

  /// Keep a connection open to /api/stream and pass every price on to [ticks].
  void startStream() {
    // In Chrome the http package waits for the whole response, so a never-ending
    // stream would never arrive. The chart still reloads every 30 seconds there.
    if (_streaming || kIsWeb) return;
    _streaming = true;
    () async {
      while (_streaming && token != null) {
        final client = http.Client();
        _streamClient = client;
        try {
          final req = http.Request('GET', _u('/api/stream'))
            ..headers.addAll(_headers);
          final resp = await client.send(req);
          if (resp.statusCode == 200) {
            await for (final line
                in resp.stream
                    .transform(utf8.decoder)
                    .transform(const LineSplitter())) {
              if (!line.startsWith('data: ')) continue;
              final js = jsonDecode(line.substring(6));
              ticks.add((
                (js['p'] as num).toDouble(),
                (js['t'] as num).toDouble(),
                js['live'] == true,
              ));
            }
          }
        } catch (_) {
          // connection dropped (phone asleep, network change): try again below
        } finally {
          client.close();
        }
        if (_streaming) await Future.delayed(const Duration(seconds: 5));
      }
      _streaming = false;
    }();
  }

  void stopStream() {
    _streaming = false;
    _streamClient?.close();
  }

  /// Result of the last try to register this phone for notifications ('' = OK).
  String registerResult = 'not tried yet';

  Future<Map<String, dynamic>> testAlert() async => await _check(
    await http
        .post(_u('/api/test-alert'), headers: _headers)
        .timeout(const Duration(seconds: 30)),
  );

  /// Ask for notification permission and give the server this phone's Firebase token.
  /// (getToken works with the server's FCM HTTP v1 sender; the newer FID API is not needed.)
  // ignore_for_file: deprecated_member_use
  Future<String> registerForNotifications() async {
    if (kIsWeb) {
      return 'Test mode in Chrome: notifications only work in the Android app.';
    }
    final fm = FirebaseMessaging.instance;
    final perm = await fm.requestPermission();
    if (perm.authorizationStatus == AuthorizationStatus.denied) {
      return 'Notifications are off. Turn them on in Android Settings > Apps > GBP/USD Signals.';
    }
    final fcm = await fm.getToken();
    if (fcm == null) return 'Could not get a notification token from Firebase.';
    await _sendToken(fcm);
    _tokenWatch ??= fm.onTokenRefresh.listen(
      (t) => _sendToken(t).catchError((_) {}),
    );
    return '';
  }

  Future<void> _sendToken(String fcm) async {
    final js = await _check(
      await http.post(
        _u('/api/devices'),
        headers: _headers,
        body: jsonEncode({'token': fcm}),
      ),
    );
    if (js['push_ready'] != true) {
      throw Exception(
        'Phone saved, but the server has no firebase-key.json yet (see README step 3).',
      );
    }
  }
}

// ---------------------------------------------------------------- app

const green = Color(0xFF22C55E);
const red = Color(0xFFEF4444);
const amber = Color(0xFFF59E0B);

class SignalsApp extends StatelessWidget {
  const SignalsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'GBP/USD Signals',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF2563EB),
          brightness: Brightness.dark,
        ),
      ),
      home: Api.instance.token == null ? const LoginPage() : const HomePage(),
    );
  }
}

class LoginPage extends StatefulWidget {
  const LoginPage({super.key});
  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final server = TextEditingController(text: Api.instance.server);
  final user = TextEditingController(text: 'daniel');
  final pass = TextEditingController();
  bool busy = false;
  String error = '';

  Future<void> _login() async {
    setState(() {
      busy = true;
      error = '';
    });
    try {
      await Api.instance.login(server.text, user.text, pass.text);
      if (!mounted) return;
      Navigator.of(context)
          .pushReplacement(MaterialPageRoute(builder: (_) => const HomePage()));
    } catch (e) {
      setState(() => error = '$e'.replaceFirst('Exception: ', ''));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('GBP/USD Signals')),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          TextField(
            controller: server,
            decoration: const InputDecoration(labelText: 'Website address'),
            keyboardType: TextInputType.url,
          ),
          TextField(
            controller: user,
            decoration: const InputDecoration(labelText: 'Username'),
          ),
          TextField(
            controller: pass,
            decoration: const InputDecoration(labelText: 'Password'),
            obscureText: true,
            onSubmitted: (_) => _login(),
          ),
          const SizedBox(height: 20),
          FilledButton(
            onPressed: busy ? null : _login,
            child: Text(busy ? 'Logging in…' : 'Log in'),
          ),
          if (error.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 16),
              child: Text(error, style: const TextStyle(color: red)),
            ),
        ],
      ),
    );
  }
}

class HomePage extends StatefulWidget {
  const HomePage({super.key});
  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> with WidgetsBindingObserver {
  Map<String, dynamic>? s;
  String error = '';
  String notice = '';
  Timer? timer;
  StreamSubscription? sub;
  StreamSubscription? tickSub;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _load();
    timer = Timer.periodic(const Duration(seconds: 30), (_) => _load());
    sub = Api.instance.onNewAlert.stream.listen((_) => _load());
    tickSub = Api.instance.ticks.stream.listen((t) {
      if (s != null && mounted) setState(() => s!['live_price'] = t.$1);
    });
    Api.instance.startStream();
    Api.instance
        .registerForNotifications()
        .then((msg) {
          Api.instance.registerResult = msg;
          if (mounted) setState(() => notice = msg);
        })
        .catchError((e) {
          final msg = '$e'.replaceFirst('Exception: ', '');
          Api.instance.registerResult = msg;
          if (mounted) setState(() => notice = msg);
        });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    timer?.cancel();
    sub?.cancel();
    tickSub?.cancel();
    Api.instance.stopStream();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _load();
      Api.instance.startStream();
    } else if (state == AppLifecycleState.paused) {
      Api.instance
          .stopStream(); // no live data while the app is in the background
    }
  }

  Future<void> _run(Future<Map<String, dynamic>> Function() call) async {
    try {
      final r = await call();
      if (!mounted) return;
      setState(() {
        s = r;
        error = '';
      });
    } on LoggedOut {
      _toLogin();
    } catch (e) {
      if (!mounted) return;
      final msg = '$e'.replaceFirst('Exception: ', '');
      setState(() => error = 'Cannot reach the website: $msg');
    }
  }

  Future<void> _load() => _run(Api.instance.state);

  void _toLogin() {
    if (!mounted) return;
    Navigator.of(context)
        .pushReplacement(MaterialPageRoute(builder: (_) => const LoginPage()));
  }

  Future<void> _test() async {
    try {
      final r = await Api.instance.testAlert();
      final problem = r['push_problem'];
      _snack(
        'Sent to ${r['phones']} phone(s)${r['telegram'] == true ? ' and Telegram' : ''}'
        '${problem != null ? '. App: $problem' : ''}',
      );
    } on LoggedOut {
      _toLogin();
    } catch (e) {
      _snack('$e'.replaceFirst('Exception: ', ''));
    }
  }

  /// Shows each link in the chain from the server to this phone, so a broken one is easy to spot.
  Future<void> _checkNotifications() async {
    final lines = <(bool, String)>[];
    if (kIsWeb) {
      _snack('Notifications only work in the Android app.');
      return;
    }
    final perm = await FirebaseMessaging.instance.getNotificationSettings();
    final allowed =
        perm.authorizationStatus == AuthorizationStatus.authorized ||
        perm.authorizationStatus == AuthorizationStatus.provisional;
    lines.add((
      allowed,
      allowed ? 'Notifications allowed on this phone' : 'Notifications are OFF for this app: Android Settings > Apps > GBP/USD Signals > Notifications',
    ));
    final reg = Api.instance.registerResult;
    lines.add((
      reg.isEmpty,
      reg.isEmpty
          ? 'This phone is registered with your server'
          : 'Phone registration: $reg',
    ));
    try {
      final st = await Api.instance.pushStatus();
      final key = st['key_file'] == true;
      lines.add((
        key,
        key ? 'Server has firebase-key.json' : 'Server has NO firebase-key.json: upload it next to docker-compose.yml, then run docker compose up -d --build',
      ));
      final n = st['devices'] ?? 0;
      lines.add((n > 0, 'Phones saved on the server: $n'));
      final last = (st['last'] as Map?) ?? {};
      if (last['time'] != null) {
        final err = last['error'];
        lines.add((
          err == null,
          err == null
              ? 'Last notification sent OK to ${last['sent']} phone(s)'
              : 'Last send failed: $err',
        ));
      } else {
        lines.add((true, 'No notification sent since the server started'));
      }
    } on LoggedOut {
      _toLogin();
      return;
    } catch (e) {
      lines.add((false, 'Server check failed: $e'));
    }
    lines.add((
      true,
      'Still nothing? Settings > Apps > GBP/USD Signals > Battery > Unrestricted',
    ));
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      builder: (_) => AlertDialog(
        title: const Text('Notification check'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              for (final (ok, text) in lines)
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(
                    ok ? Icons.check_circle : Icons.error,
                    color: ok ? green : red,
                  ),
                  title: Text(text),
                ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () async {
              Navigator.of(context).pop();
              final msg = await Api.instance
                  .registerForNotifications()
                  .catchError((e) => '$e'.replaceFirst('Exception: ', ''));
              Api.instance.registerResult = msg;
              if (mounted) setState(() => notice = msg);
              _snack(msg.isEmpty ? 'Phone registered again' : msg);
            },
            child: const Text('Register again'),
          ),
          TextButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  void _snack(String m) =>
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));

  @override
  Widget build(BuildContext context) {
    final a = s?['analysis'] as Map<String, dynamic>?;
    return Scaffold(
      appBar: AppBar(
        title: const Text('GBP/USD Signals'),
        actions: [
          PopupMenuButton<String>(
            onSelected: (v) async {
              if (v == 'refresh') {
                _snack('Checking the market…');
                await _run(Api.instance.refresh);
              } else if (v == 'test') {
                await _test();
              } else if (v == 'check') {
                await _checkNotifications();
              } else if (v == 'logout') {
                await Api.instance.logout();
                _toLogin();
              }
            },
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'refresh', child: Text('Check market now')),
              PopupMenuItem(
                value: 'test',
                child: Text('Send test notification'),
              ),
              PopupMenuItem(
                value: 'check',
                child: Text('Why no notifications?'),
              ),
              PopupMenuItem(value: 'logout', child: Text('Log out')),
            ],
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (notice.isNotEmpty) _Banner(notice, amber),
            if (error.isNotEmpty) _Banner(error, red),
            if (s?['error'] != null) _Banner('Server: ${s!['error']}', red),
            if (s == null && error.isEmpty)
              const Padding(
                padding: EdgeInsets.all(40),
                child: Center(child: CircularProgressIndicator()),
              ),
            if (s != null) _PriceCard(s!),
            if (s != null) const ChartCard(),
            if (a != null) _SignalCard(a),
            if (a != null) _ChecklistCard(a),
            const Padding(
              padding: EdgeInsets.all(8),
              child: Text(
                'Suggestions from the rules in your book, not financial advice. '
                'Check the chart in MetaTrader 5 and always use the stop loss.',
                style: TextStyle(color: Colors.grey, fontSize: 12),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

String fmt(dynamic x, [int d = 5]) =>
    x == null ? '–' : (x as num).toStringAsFixed(d);

String hm(String? iso) {
  if (iso == null) return '–';
  final t = DateTime.parse(iso).toLocal();
  return '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
}

Color statusColor(String st) =>
    st.startsWith('BUY') ? green : (st.startsWith('SELL') ? red : amber);

class _Banner extends StatelessWidget {
  const _Banner(this.text, this.color);
  final String text;
  final Color color;
  @override
  Widget build(BuildContext context) => Card(
    color: color.withValues(alpha: 0.15),
    child: Padding(padding: const EdgeInsets.all(12), child: Text(text)),
  );
}

class _PriceCard extends StatelessWidget {
  const _PriceCard(this.s);
  final Map<String, dynamic> s;
  @override
  Widget build(BuildContext context) {
    final price = s['live_price'] ?? s['analysis']?['price'];
    final open = s['market_open'] != false;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('GBP/USD', style: TextStyle(color: Colors.grey)),
            Text(
              fmt(price),
              style: const TextStyle(fontSize: 40, fontWeight: FontWeight.bold),
            ),
            Text(
              open
                  ? 'Checked ${hm(s['updated'])} · next check ${hm(s['next_check'])}'
                  : 'Market closed for the weekend',
              style: const TextStyle(color: Colors.grey),
            ),
          ],
        ),
      ),
    );
  }
}

class _SignalCard extends StatelessWidget {
  const _SignalCard(this.a);
  final Map<String, dynamic> a;
  @override
  Widget build(BuildContext context) {
    final st = a['status'] as String? ?? 'WAIT';
    final p = (a['position'] as Map?) ?? {};
    Widget row(String k, String v) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Text(k, style: const TextStyle(color: Colors.grey)),
          Text(v),
        ],
      ),
    );
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              decoration: BoxDecoration(
                color: statusColor(st),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Text(
                st,
                style: const TextStyle(
                  fontSize: 22,
                  fontWeight: FontWeight.bold,
                  color: Colors.black,
                ),
              ),
            ),
            const SizedBox(height: 10),
            Text(a['headline'] ?? '', style: const TextStyle(fontSize: 16)),
            const SizedBox(height: 4),
            Text(a['bias'] ?? '', style: const TextStyle(color: Colors.grey)),
            if (a['entry'] != null) ...[
              const Divider(height: 24),
              row(
                st.contains('STOP') ? 'Pending order at' : 'Entry',
                fmt(a['entry']),
              ),
              row(
                'Stop loss',
                '${fmt(a['stop_loss'])}  (${a['stop_pips']} pips)',
              ),
              row(
                'Take profit',
                '${fmt(a['take_profit'])}  (${a['target_pips'] ?? '–'} pips)',
              ),
              row('Reward : risk', '${a['reward_risk'] ?? '–'} : 1'),
              row('Lot size', p['ok'] == true ? '${p['lots']}' : 'too risky'),
              row('Money at risk', '\$${p['risk_usd'] ?? '–'}'),
              if (a['signal'] != null)
                row('Signal', '${a['signal']} (${a['signal_tf']})'),
            ],
            if (a['news_block'] != null) ...[
              const SizedBox(height: 8),
              Text(
                '⚠️ News soon: ${a['news_block']}',
                style: const TextStyle(color: amber),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _ChecklistCard extends StatelessWidget {
  const _ChecklistCard(this.a);
  final Map<String, dynamic> a;
  @override
  Widget build(BuildContext context) {
    final items = (a['checklist'] as List?) ?? [];
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Book checklist',
              style: TextStyle(fontWeight: FontWeight.bold),
            ),
            for (final c in items)
              ListTile(
                contentPadding: EdgeInsets.zero,
                dense: true,
                leading: Icon(
                  c['ok'] == true ? Icons.check_circle : Icons.cancel,
                  color: c['ok'] == true ? green : red,
                ),
                title: Text(c['rule'] ?? ''),
                subtitle: Text(c['detail'] ?? ''),
              ),
          ],
        ),
      ),
    );
  }
}
