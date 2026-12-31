package app.harbour.android;

import java.io.ByteArrayOutputStream;
import java.io.Closeable;
import java.io.DataInputStream;
import java.io.IOException;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.function.ToIntFunction;
import java.util.function.UnaryOperator;

/**
 * A Harbour server on this computer for the tests of what the app sends. It answers every upload with the status its
 * `answer` gives for the body, and the text its `reply` gives. Only what RecallServer uses of HTTP: a body in chunks, and one request a connection.
 */
final class PretendServer implements Closeable {

    private final ServerSocket socket = new ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"));
    private final ToIntFunction<String> answer;
    private final UnaryOperator<String> reply;

    PretendServer(ToIntFunction<String> answer) throws IOException {
        this(answer, body -> "{}");
    }

    PretendServer(ToIntFunction<String> answer, UnaryOperator<String> reply) throws IOException {
        this.answer = answer;
        this.reply = reply;
        Thread listening = new Thread(this::listen, "pretend-server");
        listening.setDaemon(true);
        listening.start();
    }

    String address() {
        return "http://127.0.0.1:" + socket.getLocalPort();
    }

    @Override
    public void close() throws IOException {
        socket.close();
    }

    private void listen() {
        while (!socket.isClosed()) {
            try (Socket client = socket.accept()) {
                DataInputStream in = new DataInputStream(client.getInputStream());
                while (!line(in).isEmpty()) continue;
                String body = body(in);
                int status = answer.applyAsInt(body);
                byte[] replied = reply.apply(body).getBytes(StandardCharsets.UTF_8);
                client.getOutputStream().write(("HTTP/1.1 " + status + " .\r\nContent-Length: " + replied.length + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
                client.getOutputStream().write(replied);
            } catch (IOException e) {
                // Closed, or the app hung up.
            }
        }
    }

    private static String body(DataInputStream in) throws IOException {
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        while (true) {
            byte[] chunk = new byte[Integer.parseInt(line(in), 16)];
            in.readFully(chunk);
            line(in);
            if (chunk.length == 0) return body.toString(StandardCharsets.UTF_8);
            body.write(chunk);
        }
    }

    private static String line(DataInputStream in) throws IOException {
        StringBuilder line = new StringBuilder();
        for (int c = in.readUnsignedByte(); c != '\n'; c = in.readUnsignedByte()) if (c != '\r') line.append((char) c);
        return line.toString();
    }
}
