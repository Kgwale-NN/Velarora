package velarora.web;

import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServlet;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Collections;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;

public final class Gateway extends HttpServlet {
    private static final Set<String> HOP_HEADERS = Set.of(
        "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
        "te", "trailer", "transfer-encoding", "upgrade", "proxy-connection"
    );
    private final HttpClient client = HttpClient.newBuilder()
        .connectTimeout(Duration.ofSeconds(5))
        .followRedirects(HttpClient.Redirect.NEVER)
        .version(HttpClient.Version.HTTP_1_1)
        .build();
    private URI upstream;

    @Override
    public void init() throws ServletException {
        if (!getServletContext().getContextPath().isEmpty()) {
            throw new ServletException("Deploy Velarora as ROOT.war");
        }
        String port = System.getenv().getOrDefault("VELARORA_API_PORT", "8081");
        if (!port.matches("[0-9]{1,5}") || Integer.parseInt(port) < 1
                || Integer.parseInt(port) > 65535) {
            throw new ServletException("VELARORA_API_PORT must be a valid TCP port");
        }
        upstream = URI.create("http://127.0.0.1:" + Integer.parseInt(port));
    }

    @Override
    protected void service(HttpServletRequest request, HttpServletResponse response)
            throws IOException, ServletException {
        String path = request.getServletPath();
        boolean read = request.getMethod().equals("GET") || request.getMethod().equals("HEAD");
        if (read && (path.startsWith("/admin/assets/") || path.startsWith("/design-assets/"))) {
            getServletContext().getNamedDispatcher("default").forward(request, response);
        } else if (read && (path.equals("/admin") || path.startsWith("/admin/"))) {
            response.setContentType("text/html; charset=UTF-8");
            response.setHeader("Cache-Control", "no-store");
            if (request.getMethod().equals("GET")) {
                try (InputStream page = getServletContext().getResourceAsStream("/WEB-INF/index.html")) {
                    if (page == null) {
                        response.sendError(503, "Velarora frontend build is missing.");
                        return;
                    }
                    page.transferTo(response.getOutputStream());
                }
            }
        } else if (request.getMethod().equals("CONNECT") || request.getMethod().equals("TRACE")) {
            response.sendError(405);
        } else {
            proxy(request, response);
        }
    }

    private void proxy(HttpServletRequest request, HttpServletResponse response) throws IOException {
        String query = request.getQueryString();
        HttpRequest.Builder forwarded;
        try {
            forwarded = HttpRequest.newBuilder(URI.create(
                upstream + request.getRequestURI() + (query == null ? "" : "?" + query)
            )).timeout(Duration.ofMinutes(5));
        } catch (IllegalArgumentException invalidUri) {
            response.sendError(400);
            return;
        }
        var excluded = hopHeaders(Collections.list(request.getHeaders("Connection")));
        for (String name : Collections.list(request.getHeaderNames())) {
            String lower = name.toLowerCase(Locale.ROOT);
            if (excluded.contains(lower) || Set.of("host", "content-length", "expect", "forwarded")
                    .contains(lower) || lower.startsWith("x-forwarded-")) {
                continue;
            }
            for (String value : Collections.list(request.getHeaders(name))) {
                forwarded.header(name, value);
            }
        }
        forwarded.header("X-Forwarded-For", request.getRemoteAddr());
        forwarded.header("X-Forwarded-Proto", request.getScheme());
        String method = request.getMethod();
        boolean hasBody = request.getContentLengthLong() > 0
            || request.getHeader("Transfer-Encoding") != null
            || (request.getContentLengthLong() < 0 && !Set.of("GET", "HEAD").contains(method));
        HttpRequest.BodyPublisher body = hasBody
            ? HttpRequest.BodyPublishers.ofInputStream(() -> {
                try {
                    return request.getInputStream();
                } catch (IOException failure) {
                    throw new UncheckedIOException(failure);
                }
            })
            : HttpRequest.BodyPublishers.noBody();
        HttpResponse<InputStream> result;
        try {
            result = client.send(forwarded.method(method, body).build(),
                HttpResponse.BodyHandlers.ofInputStream());
        } catch (InterruptedException cancelled) {
            Thread.currentThread().interrupt();
            response.sendError(502, "Velarora application request was interrupted.");
            return;
        } catch (IOException unavailable) {
            response.sendError(502, "Cannot reach the Velarora application. Check that run.py is running.");
            return;
        }
        try (InputStream data = result.body()) {
            response.setStatus(result.statusCode());
            var skipped = hopHeaders(result.headers().allValues("Connection"));
            result.headers().map().forEach((name, values) -> {
                if (!skipped.contains(name.toLowerCase(Locale.ROOT))) {
                    values.forEach(value -> response.addHeader(name,
                        name.equalsIgnoreCase("Location") ? redirect(value) : value));
                }
            });
            if (!request.getMethod().equals("HEAD")) {
                data.transferTo(response.getOutputStream());
            }
        }
    }

    private String redirect(String location) {
        String prefix = upstream.toString();
        return location.startsWith(prefix + "/") ? location.substring(prefix.length()) : location;
    }

    private static Set<String> hopHeaders(Iterable<String> values) {
        Set<String> excluded = new HashSet<>(HOP_HEADERS);
        for (String value : values) {
            for (String token : value.split(",")) {
                excluded.add(token.strip().toLowerCase(Locale.ROOT));
            }
        }
        return excluded;
    }
}
