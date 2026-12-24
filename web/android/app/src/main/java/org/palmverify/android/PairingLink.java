package org.palmverify.android;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;
import java.util.regex.Pattern;

final class PairingLink {
    private static final Pattern TOKEN = Pattern.compile("pair=[A-Za-z0-9_-]{32,128}");

    static URI fromQr(String text) {
        if (text == null || text.length() > 2048) {
            return null;
        }
        try {
            URI uri = new URI(text.trim());
            String fragment = uri.getRawFragment();
            if (origin(uri) == null || !"/scan".equals(uri.getRawPath())
                    || uri.getRawQuery() != null || fragment == null
                    || !TOKEN.matcher(fragment).matches()) {
                return null;
            }
            return uri;
        } catch (URISyntaxException ignored) {
            return null;
        }
    }

    static String origin(URI uri) {
        if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost() == null
                || uri.getRawUserInfo() != null || uri.getPort() == 0 || uri.getPort() > 65535) {
            return null;
        }
        int port = uri.getPort();
        return "https://" + uri.getHost().toLowerCase(Locale.ROOT)
                + (port == -1 || port == 443 ? "" : ":" + port);
    }
}
