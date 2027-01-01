package test;

import android.app.Activity;
import android.app.AlertDialog;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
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

/** Provisional only. Serialize SDK calls so login precedes dependent requests. */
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
                    if ("showCommunityUI".equals(action)) {
                        openAccount(current, request);
                        return;
                    }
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

    private static void closeAccount() {
        send("MobageCallback", "OnDialogComplete", "showCommunityUI");
    }

    private static void openAccount(Activity owner, JSONObject request) {
        // Keep the session that opened the dialog, even if a new login occurs.
        try {
            JSONObject response = post(request.put("action", "GetCurrentUser").put("argument", ""));
            if (!"OnGetUserCompleteSuccess".equals(response.getString("callback")))
                throw new IllegalStateException();
            JSONObject profile = new JSONObject(response.getString("message"));
            String id = profile.getString("id");
            String name = profile.getString("nickname");
            owner.runOnUiThread(() -> {
                if (owner != getActivity() || owner.isFinishing() || owner.isDestroyed()) {
                    closeAccount();
                    return;
                }
                LinearLayout panel = new LinearLayout(owner);
                int pad = Math.round(24 * owner.getResources().getDisplayMetrics().density);
                panel.setOrientation(LinearLayout.VERTICAL);
                panel.setPadding(pad, pad / 2, pad, 0);
                TextView account = new TextView(owner);
                account.setText("玩家 ID  " + id);
                panel.addView(account);
                TextView label = new TextView(owner);
                label.setText("昵称");
                label.setPadding(0, pad, 0, 0);
                panel.addView(label);
                EditText input = new EditText(owner);
                input.setSingleLine(true);
                input.setText(name);
                input.setSelectAllOnFocus(true);
                input.setHint("输入新昵称");
                panel.addView(input);
                TextView status = new TextView(owner);
                panel.addView(status);
                AlertDialog dialog = new AlertDialog.Builder(owner)
                    .setTitle("账号管理").setView(panel)
                    .setNegativeButton("关闭", null).setPositiveButton("保存", null).create();
                dialog.setOnDismissListener(ignored -> closeAccount());
                dialog.show();
                dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(button -> {
                    String value = input.getText().toString().trim();
                    if (value.isEmpty() || value.getBytes(java.nio.charset.StandardCharsets.UTF_8).length > 256) {
                        input.setError("昵称不能为空，且不能超过 256 字节");
                        return;
                    }
                    dialog.setCancelable(false);
                    dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);
                    button.setEnabled(false);
                    input.setEnabled(false);
                    status.setText("正在保存…");
                    queue.execute(() -> {
                        boolean saved;
                        try {
                            JSONObject result = post(request.put("action", "UpdateNickname").put("argument", value));
                            saved = value.equals(result.getString("nickname"));
                        } catch (Exception ex) {
                            saved = false;
                        }
                        final boolean success = saved;
                        owner.runOnUiThread(() -> {
                            if (!dialog.isShowing()) return;
                            if (success) {
                                Toast.makeText(owner, "昵称已保存", Toast.LENGTH_SHORT).show();
                                dialog.dismiss();
                                return;
                            }
                            status.setText("未能确认保存结果，请重新打开账号管理核对。");
                            dialog.setCancelable(true);
                            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);
                            input.setEnabled(true);
                            button.setEnabled(true);
                        });
                    });
                });
            });
        } catch (Exception ex) {
            owner.runOnUiThread(() -> Toast.makeText(owner, "无法读取账号，请重新登录", Toast.LENGTH_SHORT).show());
            closeAccount();
        }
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
