package tradeflow.risk;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.SpanContext;
import org.apache.kafka.clients.admin.Admin;
import org.apache.kafka.clients.admin.NewTopic;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.ConsumerRecords;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.errors.TopicExistsException;
import org.apache.kafka.common.errors.WakeupException;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.apache.kafka.common.serialization.StringSerializer;

import java.math.BigDecimal;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import java.util.concurrent.ExecutionException;

// Risk check. No tracing code: the OpenTelemetry Java agent, injected by the operator,
// traces Kafka and JDBC and carries the trace context through the message headers.
public class Main {
    static final String IN = env("TOPIC_IN", "orders.new");
    static final String OUT = env("TOPIC_OUT", "orders.checked");
    static final BigDecimal LIMIT = new BigDecimal(env("RISK_MAX_NOTIONAL", "1000000"));
    static final int WINDOW_MINUTES = Integer.parseInt(env("EXPOSURE_WINDOW_MINUTES", "60"));
    static final ObjectMapper JSON = new ObjectMapper();
    static volatile boolean running = true;
    static final String FLAGD = env("FLAGD_URL", "http://flagd.tradeflow.svc.cluster.local:8016");
    static final HttpClient HTTP = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(1)).build();
    static int cachedDelay = 0;
    static long cachedAt = 0;

    // Fault flag from flagd (OFREP). Any error means "no fault".
    static int delayMs() {
        long now = System.currentTimeMillis();
        if (now - cachedAt < 5000) return cachedDelay;
        cachedAt = now;
        try {
            HttpRequest req = HttpRequest.newBuilder(URI.create(FLAGD + "/ofrep/v1/evaluate/flags/risk-delay-ms"))
                    .timeout(Duration.ofSeconds(1)).header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString("{\"context\":{}}")).build();
            HttpResponse<String> r = HTTP.send(req, HttpResponse.BodyHandlers.ofString());
            cachedDelay = r.statusCode() == 200 ? JSON.readTree(r.body()).path("value").asInt(0) : 0;
        } catch (Exception e) {
            cachedDelay = 0;
        }
        return cachedDelay;
    }

    static String env(String k, String d) {
        String v = System.getenv(k);
        return (v == null || v.isBlank()) ? d : v;
    }

    static void log(String level, String msg, Map<String, Object> fields) {
        ObjectNode n = JSON.createObjectNode();
        n.put("time", Instant.now().toString());
        n.put("level", level);
        n.put("msg", msg);
        SpanContext sc = Span.current().getSpanContext();
        if (sc.isValid()) {
            n.put("trace_id", sc.getTraceId());
            n.put("span_id", sc.getSpanId());
        }
        fields.forEach(n::putPOJO);
        System.out.println(n);
    }

    static Connection connect() throws InterruptedException {
        String url = "jdbc:postgresql://" + env("PGHOST", "postgres") + ":5432/" + env("PGDATABASE", "tradeflow");
        for (int i = 0; i < 60; i++) {
            try {
                Connection c = DriverManager.getConnection(url, System.getenv("PGUSER"), System.getenv("PGPASSWORD"));
                try (Statement s = c.createStatement()) {
                    s.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS risk_reason text");
                }
                return c;
            } catch (SQLException e) {
                log("INFO", "waiting for database and orders table", Map.of("error", String.valueOf(e.getMessage())));
                Thread.sleep(2000);
            }
        }
        throw new IllegalStateException("database not reachable");
    }

    static void ensureTopic(Properties base) throws InterruptedException {
        try (Admin admin = Admin.create(base)) {
            admin.createTopics(List.of(new NewTopic(OUT, 3, (short) 1))).all().get();
        } catch (ExecutionException e) {
            if (!(e.getCause() instanceof TopicExistsException)) throw new RuntimeException(e);
        }
    }

    static BigDecimal exposure(Connection c, String client) throws SQLException {
        try (PreparedStatement ps = c.prepareStatement(
                "SELECT COALESCE(SUM(qty * price), 0) FROM orders WHERE client_id = ? AND status IN ('RISK_APPROVED', 'FILLED', 'SETTLED') AND created_at > now() - make_interval(mins => ?)")) {
            ps.setString(1, client);
            ps.setInt(2, WINDOW_MINUTES);
            try (ResultSet rs = ps.executeQuery()) {
                rs.next();
                return rs.getBigDecimal(1);
            }
        }
    }

    static boolean setStatus(Connection c, String id, String status, String reason) throws SQLException {
        try (PreparedStatement ps = c.prepareStatement(
                "UPDATE orders SET status = ?, risk_reason = ?, updated_at = now() WHERE id = ?::uuid AND status = 'NEW'")) {
            ps.setString(1, status);
            ps.setString(2, reason);
            ps.setString(3, id);
            return ps.executeUpdate() == 1;
        }
    }

    static void skipped(String id) {
        Span.current().setAttribute("risk.decision", "SKIPPED_NOT_NEW");
        log("INFO", "duplicate or replayed message skipped", Map.of("order_id", id));
    }

    public static void main(String[] args) throws Exception {
        Properties base = new Properties();
        base.put("bootstrap.servers", env("KAFKA_BROKERS", "kafka:9092"));
        ensureTopic(base);
        Connection db = connect();

        Properties cp = new Properties();
        cp.putAll(base);
        cp.put("group.id", "risk");
        cp.put("enable.auto.commit", "false");
        cp.put("auto.offset.reset", "earliest");
        cp.put("key.deserializer", StringDeserializer.class.getName());
        cp.put("value.deserializer", StringDeserializer.class.getName());

        Properties pp = new Properties();
        pp.putAll(base);
        pp.put("key.serializer", StringSerializer.class.getName());
        pp.put("value.serializer", StringSerializer.class.getName());
        pp.put("acks", "1");
        pp.put("linger.ms", "5");

        try (KafkaConsumer<String, String> consumer = new KafkaConsumer<>(cp);
             KafkaProducer<String, String> producer = new KafkaProducer<>(pp)) {
            Runtime.getRuntime().addShutdownHook(new Thread(() -> { running = false; consumer.wakeup(); }));
            consumer.subscribe(List.of(IN));
            log("INFO", "risk consuming", Map.of("topic", IN, "limit", LIMIT));
            while (running) {
                ConsumerRecords<String, String> records;
                try {
                    records = consumer.poll(Duration.ofSeconds(1));
                } catch (WakeupException e) {
                    break;
                }
                for (ConsumerRecord<String, String> r : records) {
                    try {
                        int d = delayMs();
                        if (d > 0) { Span.current().setAttribute("fault.risk_delay_ms", d); Thread.sleep(d); }
                        JsonNode o = JSON.readTree(r.value());
                        String id = o.get("order_id").asText();
                        String client = o.get("client_id").asText();
                        BigDecimal notional = new BigDecimal(o.get("qty").asText()).multiply(new BigDecimal(o.get("price").asText()));
                        Span.current().setAttribute("order.id", id);
                        Span.current().setAttribute("client.id", client);
                        BigDecimal after = exposure(db, client).add(notional);
                        if (after.compareTo(LIMIT) > 0) {
                            String reason = "exposure limit exceeded: " + after.toPlainString() + " > " + LIMIT.toPlainString();
                            if (!setStatus(db, id, "REJECTED", reason)) { skipped(id); continue; }
                            Span.current().setAttribute("risk.decision", "REJECTED");
                            log("INFO", "order rejected", Map.of("order_id", id, "client_id", client, "reason", reason));
                        } else {
                            if (!setStatus(db, id, "RISK_APPROVED", null)) { skipped(id); continue; }
                            producer.send(new ProducerRecord<>(OUT, client, r.value())).get();
                            Span.current().setAttribute("risk.decision", "APPROVED");
                            log("INFO", "order approved", Map.of("order_id", id, "client_id", client));
                        }
                    } catch (Exception e) {
                        Span.current().recordException(e);
                        log("ERROR", "risk check failed, message skipped", Map.of("error", String.valueOf(e.getMessage())));
                    }
                }
                if (!records.isEmpty()) consumer.commitSync();
            }
        }
    }
}
