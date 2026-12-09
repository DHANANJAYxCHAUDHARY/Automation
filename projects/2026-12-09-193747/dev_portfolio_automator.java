import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Base64;
import java.util.Objects;
import java.util.logging.Level;
import java.util.logging.Logger;

/**
 * DevPortfolioAutomator
 *
 * An automated pipeline that orchestrates:
 * 1. Code synthesis via Google Gemini API.
 * 2. Automatic repository updates on GitHub via GitHub REST API.
 * 3. Professional social media updates on LinkedIn via UGC API.
 */
class DevPortfolioAutomator {

    private static final Logger LOGGER = Logger.getLogger(DevPortfolioAutomator.class.getName());
    private static final HttpClient HTTP_CLIENT = HttpClient.newBuilder()
            .version(HttpClient.Version.HTTP_2)
            .connectTimeout(Duration.ofSeconds(15))
            .build();

    // Configuration record for pipeline credentials
    public record Config(
            String geminiApiKey,
            String githubToken,
            String repoOwner,
            String repoName,
            String linkedinToken,
            String linkedinAuthorUrn
    ) {
        public static Config fromEnv() {
            return new Config(
                    getRequiredEnv("GEMINI_API_KEY"),
                    getRequiredEnv("GITHUB_TOKEN"),
                    getRequiredEnv("GITHUB_REPO_OWNER"),
                    getRequiredEnv("GITHUB_REPO_NAME"),
                    getRequiredEnv("LINKEDIN_ACCESS_TOKEN"),
                    getRequiredEnv("LINKEDIN_AUTHOR_URN")
            );
        }

        private static String getRequiredEnv(String name) {
            String val = System.getenv(name);
            if (val == null || val.isBlank()) {
                throw new IllegalStateException("Missing required environment variable: " + name);
            }
            return val.trim();
        }
    }

    /**
     * Service to interact with the Google Gemini API.
     */
    public static class GeminiService {
        private static final String GEMINI_URL =
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key=";
        private final String apiKey;

        public GeminiService(String apiKey) {
            this.apiKey = apiKey;
        }

        public String generateContent(String prompt) throws IOException, InterruptedException {
            String safePrompt = prompt.replace("\"", "\\\"").replace("\n", "\\n");
            String requestBody = """{
                "contents": [{
                    "parts": [{"text": "%s"}]
                }]
            }""".formatted(safePrompt);

            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(GEMINI_URL + apiKey))
                    .header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(requestBody, StandardCharsets.UTF_8))
                    .build();

            HttpResponse<String> response = HTTP_CLIENT.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() != 200) {
                throw new RuntimeException("Gemini API error (status " + response.statusCode() + "): " + response.body());
            }
            return extractGeminiText(response.body());
        }

        private String extractGeminiText(String json) {
            int textIdx = json.indexOf("\"text\":\"");
            if (textIdx == -1) {
                return "// Generated snippet placeholder (Failed to parse response)";
            }
            int start = textIdx + 8;
            int end = json.indexOf("\"", start);
            return json.substring(start, end).replace("\\n", "\n").replace("\\\"", "\"");
        }
    }

    /**
     * Service to interact with the GitHub REST API.
     */
    public static class GitHubService {
        private final String token;
        private final String owner;
        private final String repo;

        public GitHubService(String token, String owner, String repo) {
            this.token = token;
            this.owner = owner;
            this.repo = repo;
        }

        public void commitFile(String filePath, String content, String commitMessage) throws IOException, InterruptedException {
            String encodedContent = Base64.getEncoder().encodeToString(content.getBytes(StandardCharsets.UTF_8));
            String url = String.format("https://api.github.com/repos/%s/%s/contents/%s", owner, repo, filePath);

            String payload = """{
                "message": "%s",
                "content": "%s"
            }""".formatted(commitMessage.replace("\"", "\\\""), encodedContent);

            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(url))
                    .header("Authorization", "Bearer " + token)
                    .header("Accept", "application/vnd.github+json")
                    .header("X-GitHub-Api-Version", "2022-11-28")
                    .header("Content-Type", "application/json")
                    .PUT(HttpRequest.BodyPublishers.ofString(payload, StandardCharsets.UTF_8))
                    .build();

            HttpResponse<String> response = HTTP_CLIENT.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() != 200 && response.statusCode() != 201) {
                throw new RuntimeException("GitHub API error (status " + response.statusCode() + "): " + response.body());
            }
            LOGGER.info("Successfully committed " + filePath + " to " + owner + "/" + repo);
        }
    }

    /**
     * Service to interact with LinkedIn UGC Post API.
     */
    public static class LinkedInService {
        private static final String LINKEDIN_POST_URL = "https://api.linkedin.com/v2/ugcPosts";
        private final String token;
        private final String authorUrn;

        public LinkedInService(String token, String authorUrn) {
            this.token = token;
            this.authorUrn = authorUrn;
        }

        public void publishPost(String commentary) throws IOException, InterruptedException {
            String safeCommentary = commentary.replace("\"", "\\\"").replace("\n", "\\n");
            String payload = """{
                "author": "%s",
                "lifecycleState": "PUBLISHED",
                "specificContent": {
                    "com.linkedin.ugc.ShareContent": {
                        "shareCommentary": {
                            "text": "%s"
                        },
                        "shareMediaCategory": "NONE"
                    }
                },
                "visibility": {
                    "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
                }
            }""".formatted(authorUrn, safeCommentary);

            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(LINKEDIN_POST_URL))
                    .header("Authorization", "Bearer " + token)
                    .header("Content-Type", "application/json")
                    .header("X-Restli-Protocol-Version", "2.0.0")
                    .POST(HttpRequest.BodyPublishers.ofString(payload, StandardCharsets.UTF_8))
                    .build();

            HttpResponse<String> response = HTTP_CLIENT.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() != 201) {
                throw new RuntimeException("LinkedIn API error (status " + response.statusCode() + "): " + response.body());
            }
            LOGGER.info("Successfully published update to LinkedIn.");
        }
    }

    public static void main(String[] args) {
        try {
            Config config = Config.fromEnv();
            GeminiService gemini = new GeminiService(config.geminiApiKey());
            GitHubService gitHub = new GitHubService(config.githubToken(), config.repoOwner(), config.repoName());
            LinkedInService linkedIn = new LinkedInService(config.linkedinToken(), config.linkedinAuthorUrn());

            LOGGER.info("Starting developer portfolio automation task...");

            // Step 1: Synthesize code using Gemini
            String prompt = "Write a production-ready Java utility class for rate limiting HTTP requests with token bucket algorithm. Output code only.";
            LOGGER.info("Requesting code generation from Gemini API...");
            String generatedCode = gemini.generateContent(prompt);

            // Step 2: Commit generated code to GitHub
            String targetPath = "src/main/java/RateLimiter.java";
            String commitMessage = "feat: add rate-limiter implementation generated by automated pipeline";
            LOGGER.info("Pushing generated code to GitHub...");
            gitHub.commitFile(targetPath, generatedCode, commitMessage);

            // Step 3: Generate and share summary to LinkedIn
            String linkedinPrompt = "Write an engaging, professional LinkedIn post announcing a newly committed Java Token Bucket Rate Limiter utility. Include relevant tech hashtags.";
            String socialPost = gemini.generateContent(linkedinPrompt);

            LOGGER.info("Publishing developer update to LinkedIn...");
            linkedIn.publishPost(socialPost);

            LOGGER.info("Workflow successfully completed!");
        } catch (Exception e) {
            LOGGER.log(Level.SEVERE, "Pipeline execution failed", e);
            System.exit(1);
        }
    }
}