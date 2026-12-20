package test;

import android.app.Activity;
import android.content.SharedPreferences;
import android.util.Log;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.lang.ref.WeakReference;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONObject;

/** Test compatibility only. Serialize SDK calls so login precedes dependent requests. */
public final class MobageBridge {
    private static final ExecutorService queue = Executors.newSingleThreadExecutor();
    private static volatile WeakReference<Activity> activity = new WeakReference<>(null);
    private static String session = "";

    public static void initialize(Activity value) {
        activity = new WeakReference<>(value);
    }

    public static Activity getActivity() {
        return activity.get();
    }

    public static void call(final String action, final String argument) {
        queue.execute(new Runnable() {
            public void run() {
                try {
                    Activity current = getActivity();
                    if (current == null) throw new IllegalStateException();
                    SharedPreferences prefs = current.getSharedPreferences("MobageSDK", 0);
                    String device = prefs.getString("device", null);
                    if (device == null) {
                        device = UUID.randomUUID().toString();
                        if (!prefs.edit().putString("device", device).commit())
                            throw new IllegalStateException();
                    }
                    JSONObject request = new JSONObject().put("action", action)
                        .put("device_id", device).put("session_id", session)
                        .put("argument", argument == null ? "" : argument);
                    JSONObject result = post(request);
                    String callback = result.getString("callback");
                    if ("addLoginListenerComp".equals(callback))
                        session = result.getString("session_id");
                    if ("LogoutComp".equals(callback)) session = "";
                    String target = action.startsWith("loadAd") && argument != null
                            && !argument.isEmpty() ? argument : "MobageCallback";
                    send(target, callback, result.getString("message"));
                } catch (Exception ex) {
                    Log.w("MobageBridge", action + " failed: " + ex.getClass().getSimpleName());
                    send("MobageCallback", failure(action),
                         "{\"code\":503,\"description\":\"Service unavailable\"}");
                }
            }
        });
    }

    private static String failure(String action) {
        switch (action) {
            case "CheckLoginStatus": case "LoginDialog": return "addLoginListenerError";
            case "Logout": case "ForceLogout": return "LogoutCancel";
            case "AuthorizeToken": return "AuthorizeTokenError";
            case "GetUser": case "GetCurrentUser": return "OnGetUserCompleteError";
            case "GetUsers": case "GetFriends": case "GetFriendsWithGame": return "OnGetUsersCompleteError";
            case "getBalance": return "OnGetBalanceError";
            case "ContinueTransaction": case "CreateTransaction": return "TransactionWithDialogCompleteError";
            default: return action.endsWith("Transaction") ? "TransactionCompleteError" : "";
        }
    }

    private static JSONObject post(JSONObject request) throws Exception {
        URL url = new URL("http://127.0.0.1:53164/~app03/MobageSDK");
        HttpURLConnection connection = (HttpURLConnection) url.openConnection(Proxy.NO_PROXY);
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(3000);
            connection.setReadTimeout(5000);
            connection.setRequestMethod("POST");
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setDoOutput(true);
            byte[] body = request.toString().getBytes("UTF-8");
            connection.setFixedLengthStreamingMode(body.length);
            try (OutputStream out = connection.getOutputStream()) {
                out.write(body);
            }
            try (InputStream in = connection.getInputStream()) {
                ByteArrayOutputStream response = new ByteArrayOutputStream();
                byte[] buffer = new byte[4096];
                int count;
                while ((count = in.read(buffer)) != -1) response.write(buffer, 0, count);
                return new JSONObject(response.toString("UTF-8"));
            }
        } finally {
            connection.disconnect();
        }
    }

    private static void send(final String target, final String callback, final String message) {
        Activity current = getActivity();
        if (current == null || callback.isEmpty()) return;
        current.runOnUiThread(new Runnable() {
            public void run() {
                try {
                    Class.forName("com.unity3d.player.UnityPlayer")
                        .getMethod("UnitySendMessage", String.class, String.class, String.class)
                        .invoke(null, target, callback, message);
                } catch (ReflectiveOperationException ex) {
                    Log.e("MobageBridge", "Unity callback unavailable", ex);
                }
            }
        });
    }
}
