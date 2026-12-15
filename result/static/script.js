const get = id => document.getElementById(id);

let fetching = false;

async function fetchResults() {

    if (fetching) {
        return;
    }

    fetching = true;

    get("refresh-btn").disabled = true;

    try {

        const response = await fetch("/api/results", {
            cache: "no-store",
            signal: AbortSignal.timeout(10000)
        });

        if (!response.ok) {
            throw new Error("Database unavailable");
        }

        const data = await response.json();

        // Update summary cards

        get("total").textContent = data.total;

        get("leader").textContent = data.leader;

        get("leader").style.color =
            data.leader === "Python" ? "#60a5fa" :
            data.leader === "Java" ? "#fb923c" :
            "#f8fafc";

        // Update vote counts

        get("python-count").textContent = data.python;

        get("java-count").textContent = data.java;

        // Update percentages

        get("python-percentage").textContent =
            data.python_percentage.toFixed(1) + "%";

        get("java-percentage").textContent =
            data.java_percentage.toFixed(1) + "%";

        // Update progress bars

        get("python-bar").style.width =
            data.python_percentage + "%";

        get("java-bar").style.width =
            data.java_percentage + "%";

        // Update database status

        get("database-status").textContent = "Online";

        get("database-status").style.color = "#22c55e";

        get("status").textContent = "Live Results";

        get("status-dot").className = "dot online";

        // Update timestamp

        get("last-updated").textContent =
            "Last updated: " +
            new Date().toLocaleTimeString();

    } catch (error) {

        get("database-status").textContent = "Unavailable";

        get("database-status").style.color = "#ef4444";

        get("status").textContent = "Results Unavailable";

        get("status-dot").className = "dot offline";

        get("last-updated").textContent =
            "Unable to refresh. Displayed results may be outdated.";

    } finally {

        fetching = false;

        get("refresh-btn").disabled = false;

    }
}

get("refresh-btn").addEventListener(
    "click",
    fetchResults
);

// Initial request

fetchResults();

// Automatically refresh every 3 seconds

setInterval(fetchResults, 3000);