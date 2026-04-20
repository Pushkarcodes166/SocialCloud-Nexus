// UI State Management & Data Pipeline
const authContainer = document.getElementById('auth-container');
const dashboardContainer = document.getElementById('dashboard-container');
const displayUser = document.getElementById('display-user');
const authForm = document.getElementById('auth-form');
const authError = document.getElementById('auth-error');
const tabLogin = document.getElementById("tab-login");
const tabSignup = document.getElementById("tab-signup");
const emailInput = document.getElementById("email");
const authSubmit = document.getElementById("auth-submit");

let isLoginMode = true;
let currentUser = null;
let currentUserRole = 'user';
let authToken = null;

let rawDataCache = []; 
let activeFeatures = []; // X Features for Scikit-Learn
let activeTarget = ""; // Y Feature

function showToast(message) {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => { toast.remove(); }, 4000);
}

// Secured Fetch Wrapper
async function authFetch(url, options = {}) {
    options.headers = options.headers || {};
    if (authToken) {
        options.headers['Authorization'] = `Bearer ${authToken}`;
    }
    const res = await fetch(url, options);
    if (res.status === 401) {
        document.getElementById('logout-btn').click();
        showToast("Session expired or unauthorized. Please log in.");
        throw new Error("Unauthorized");
    }
    return res;
}

// Authentication
tabLogin.addEventListener('click', () => {
    isLoginMode = true;
    tabLogin.classList.add('active');
    tabSignup.classList.remove('active');
    emailInput.style.display = 'none';
    emailInput.required = false;
    authSubmit.textContent = "Access Dashboard";
});

tabSignup.addEventListener('click', () => {
    isLoginMode = false;
    tabSignup.classList.add('active');
    tabLogin.classList.remove('active');
    emailInput.style.display = 'block';
    emailInput.required = true;
    authSubmit.textContent = "Create Account";
});

authForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const username = document.getElementById('username').value;
    const password = document.getElementById('password').value;
    const email = document.getElementById('email').value;
    const endpoint = isLoginMode ? '/api/login' : '/api/signup';
    const payload = isLoginMode ? { username, password } : { username, email, password };

    try {
        const response = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await response.json();

        if (response.ok) {
            if (isLoginMode) {
                currentUser = data.username;
                currentUserRole = data.role;
                authToken = data.token; // Save JWT
                displayUser.textContent = currentUser;
                
                if (currentUserRole === 'admin') {
                    document.getElementById('nav-admin').style.display = 'block';
                }

                authContainer.style.display = 'none';
                dashboardContainer.style.display = 'flex';
                
                loadDashboardData();
                loadDatasetExplorer();
                showToast("Identity verified. Welcome to Cloud Nexus.");
            } else {
                tabLogin.click();
                authError.style.color = '#2ed573';
                authError.textContent = "Account created! Please log in.";
            }
        } else {
            authError.style.color = '#ff4757';
            authError.textContent = data.error || "Authentication failed.";
        }
    } catch (err) {
        authError.textContent = "Server connection lost.";
    }
});

document.getElementById('logout-btn').addEventListener('click', () => {
    currentUser = null;
    currentUserRole = 'user';
    authToken = null;
    authContainer.style.display = 'block';
    dashboardContainer.style.display = 'none';
    authForm.reset();
    authError.textContent = '';
    document.querySelector('[data-target="view-dashboard"]').click();
});

// Sidebar Navigation
const navBtns = document.querySelectorAll('.nav-btn[data-target]');
const views = document.querySelectorAll('.content-view');

navBtns.forEach(btn => {
    btn.addEventListener('click', () => {
        navBtns.forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        const targetId = btn.getAttribute('data-target');
        views.forEach(v => {
            v.style.display = 'none';
            v.classList.remove('active-view');
        });
        const view = document.getElementById(targetId);
        view.style.display = 'block';
        view.classList.add('active-view');
        
        if(targetId === 'view-profile') loadLogs();
        if(targetId === 'view-admin') loadAdminConsole();
        if(targetId === 'view-dashboard') loadDashboardData();
    });
});

document.getElementById('dl-pdf-btn').addEventListener('click', () => {
    showToast("Compiling active telemetry into PDF Document...");
    // Fallback: Passing JWT via URL because href doesn't attach Authorization Headers
    window.location.href = `/api/report?token=${authToken}`;
});

// Dynamic Dataset Switching
document.getElementById('dataset-selector').addEventListener('change', async (e) => {
    const v = e.target.value;
    try {
        const res = await authFetch('/api/switch_dataset', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ dataset_id: v })
        });
        if(res.ok) {
            const d = await res.json();
            showToast(d.message);
            loadDashboardData();
            loadDatasetExplorer();
        }
    } catch(err) { console.error(err); }
});

// ----------------------------------------------------
// Dynamic Dashboard Data & Charts
// ----------------------------------------------------
let appChartInstance = null;
let scatterChartInstance = null;

async function loadDashboardData() {
    try {
        const res = await authFetch('/api/stats');
        const data = await res.json();
        
        document.getElementById('dashboard-title').textContent = data.dataset_name;
        document.getElementById('kpi-users').textContent = data.total_records;

        // Populate KPIs dynamically depending on Active Dataset
        for(let i=0; i<3; i++) {
            const nodeLbl = document.getElementById(`kpi-label-${i}`);
            const nodeVal = document.getElementById(`kpi-val-${i}`);
            if(data.kpis && data.kpis[i]) {
                nodeLbl.textContent = data.kpis[i].name;
                nodeVal.textContent = data.kpis[i].value;
                document.getElementById(`kpi-node-${i}`).style.display = 'block';
            } else {
                document.getElementById(`kpi-node-${i}`).style.display = 'none';
            }
        }
        
        activeFeatures = data.features || [];
        activeTarget = data.target || "";
        
        buildDynamicSliders();
        renderCharts(data);
    } catch (err) { console.error(err); }
}

function buildDynamicSliders() {
    const container = document.getElementById('dynamic-sliders');
    container.innerHTML = "";
    
    if(activeFeatures.length === 0) {
        container.innerHTML = "<p>No usable Machine Learning vectors found in active dataset.</p>";
        return;
    }
    
    activeFeatures.forEach((feat, idx) => {
        const cleanName = feat.replace(/_/g, " ");
        container.innerHTML += `
            <div class="input-group">
                <label>${cleanName} (<span id="val-${feat}">50</span>)</label>
                <input type="range" id="sim-${feat}" data-feature="${feat}" min="0" max="300" value="50">
            </div>
        `;
    });
    
    // Add real-time event listeners to new sliders
    setTimeout(() => {
        activeFeatures.forEach(feat => {
            const slider = document.getElementById(`sim-${feat}`);
            const lbl = document.getElementById(`val-${feat}`);
            if(slider && lbl) {
                slider.oninput = () => { lbl.textContent = slider.value; }
            }
        });
    }, 100);
    
    // Auto-generate a "Run Machine Learning" button
    container.innerHTML += `<button class="primary-btn mt-4" id="dynamic-run-ml">🚀 Execute Matrix Prediction</button>`;
    
    setTimeout(() => {
        document.getElementById('dynamic-run-ml').addEventListener('click', async () => {
            const payload = {};
            activeFeatures.forEach(feat => {
                payload[feat] = document.getElementById(`sim-${feat}`).value;
            });
            const res = await authFetch('/api/predict', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            if(res.ok) {
                const d = await res.json();
                document.getElementById('prediction-target').textContent = `Predicted ${d.target_name.replace(/_/g, " ")}`;
                document.getElementById('prediction-result').textContent = `${d.prediction.toFixed(2)}`;
                showToast(`AI Pipeline predicted: ${d.prediction.toFixed(2)}`);
            }
        });
    }, 150);
}

Chart.defaults.color = "#a4b0be";
Chart.defaults.font.family = "'Inter', sans-serif";

function renderCharts(data) {
    if (appChartInstance) appChartInstance.destroy();
    if (scatterChartInstance) scatterChartInstance.destroy();

    const ctxApp = document.getElementById('appChart').getContext('2d');
    appChartInstance = new Chart(ctxApp, {
        type: 'pie',
        data: {
            labels: Object.keys(data.distribution),
            datasets: [{
                data: Object.values(data.distribution),
                backgroundColor: ['#ff4757', '#2ed573', '#1e90ff', '#ffa502', '#a4b0be'],
                borderColor: '#0d1117',
                borderWidth: 2
            }]
        },
        options: { responsive: true, maintainAspectRatio: false }
    });

    if(activeFeatures.length >= 2) {
        document.getElementById('scatter-title').textContent = `${activeFeatures[0].replace(/_/g," ")} vs ${activeFeatures[1].replace(/_/g," ")}`;
        const scatterData = data.chart_data.map(d => ({ x: d[activeFeatures[0]], y: d[activeFeatures[1]] }));
        const ctxScatter = document.getElementById('scatterChart').getContext('2d');
        scatterChartInstance = new Chart(ctxScatter, {
            type: 'scatter',
            data: {
                datasets: [{
                    label: 'Global Telemetry Plot',
                    data: scatterData,
                    backgroundColor: 'rgba(255, 71, 87, 0.7)',
                    borderColor: '#ff4757',
                }]
            },
            options: {
                responsive: true, maintainAspectRatio: false,
                scales: {
                    x: { title: { display: true, text: activeFeatures[0].replace(/_/g," ") } },
                    y: { title: { display: true, text: activeFeatures[1].replace(/_/g," ") } }
                }
            }
        });
    }
}

// ----------------------------------------------------
// Data Explorer Functionality
// ----------------------------------------------------
async function loadDatasetExplorer() {
    try {
        const res = await authFetch('/api/dataset');
        if(res.ok) {
            rawDataCache = await res.json();
            renderDynamicTable(rawDataCache);
        }
    } catch (e) { console.error("Data table failed."); }
}

function renderDynamicTable(dataArray) {
    const head = document.getElementById("data-table-head");
    const tbody = document.getElementById("data-table-body");
    
    if(!dataArray || dataArray.length === 0) {
        tbody.innerHTML = "<tr><td>Empty Dataset</td></tr>";
        return;
    }
    
    // Dynamic Headers based on CSV schema
    const keys = Object.keys(dataArray[0]);
    head.innerHTML = "<tr>" + keys.map(k => `<th>${k.replace(/_/g," ")}</th>`).join('') + "</tr>";
    
    tbody.innerHTML = "";
    dataArray.forEach(row => {
        const tds = keys.map(k => {
           if(k === activeTarget) return `<td style="color:var(--secondary)"><strong>${row[k]}</strong></td>`;
           return `<td>${row[k]}</td>`;
        }).join('');
        tbody.innerHTML += `<tr>${tds}</tr>`;
    });
}

document.getElementById('data-search').addEventListener('input', (e) => {
    const v = e.target.value.toLowerCase();
    // In multi-datasets, search everything string-based
    const filtered = rawDataCache.filter(r => {
        return Object.values(r).join(" ").toLowerCase().includes(v);
    });
    renderDynamicTable(filtered);
});

document.getElementById('export-csv-btn').addEventListener('click', () => {
    if(rawDataCache.length === 0) return;
    const header = Object.keys(rawDataCache[0]).join(",");
    const rows = rawDataCache.map(r => Object.values(r).join(",")).join("\n");
    const csvStr = header + "\n" + rows;
    
    const blob = new Blob([csvStr], { type: 'text/csv' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `exported_lake_data_${new Date().getTime()}.csv`;
    a.click();
    window.URL.revokeObjectURL(url);
});

// ----------------------------------------------------
// AWS File Uploader
// ----------------------------------------------------
document.getElementById('aws-file-input').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if(!file) return;
    
    document.getElementById('aws-upload-msg').style.display = 'block';
    document.getElementById('aws-upload-msg').textContent = `Uploading ${file.name}...`;
    
    const formData = new FormData();
    formData.append("file", file);
    
    try {
        const res = await authFetch('/api/aws/upload', { method: 'POST', body: formData });
        const data = await res.json();
        
        if(res.ok) {
            document.getElementById('aws-upload-msg').textContent = data.message;
            // Hot swap drop-down UI to avoid confusion
            document.getElementById('dataset-selector').value = "";
            showToast("Custom File uploaded. Machine Learning pipeline successfully retrained.");
            loadDashboardData();
            loadDatasetExplorer();
        } else {
            document.getElementById('aws-upload-msg').style.color = '#ff4757';
            document.getElementById('aws-upload-msg').textContent = data.error;
        }
    } catch(err) {
        document.getElementById('aws-upload-msg').textContent = "Upload pipeline failed.";
    }
});

// ----------------------------------------------------
// Advanced NLP Analyzer & Strategy Generator
// ----------------------------------------------------
document.getElementById('run-nlp-btn').addEventListener('click', async () => {
    const text = document.getElementById('nlp-input').value;
    const niche = document.getElementById('nlp-niche').value || 'General';
    const product = document.getElementById('nlp-product').value || 'Product';
    
    if(!text) {
        showToast("Please provide a text description to analyze.");
        return;
    }
    
    showToast("Executing Computational ML Strategy...");
    const res = await authFetch('/api/strategy', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({text: text, niche: niche, product: product})
    });
    
    if(res.ok) {
        const data = await res.json();
        document.getElementById('nlp-result').style.display = 'block';
        
        // Populate Strategic Nodes
        document.getElementById('nlp-plat').textContent = data.platform_strategy;
        document.getElementById('nlp-angle').textContent = data.angle_strategy;
        document.getElementById('nlp-format').textContent = data.format_strategy;
        document.getElementById('nlp-hashtags').textContent = data.hashtags;
        document.getElementById('nlp-copywriting').textContent = data.copy_audit;
        
        // Populate Meta Nodes
        document.getElementById('nlp-score').textContent = data.metrics.polarity;
        document.getElementById('nlp-sub-score').textContent = data.metrics.subjectivity;
        document.getElementById('nlp-read-score').textContent = data.metrics.readability;
    }
});

// ----------------------------------------------------
// Admin & User Log Fetching
// ----------------------------------------------------
async function loadLogs() {
    try {
        const res = await authFetch('/api/logs');
        if(res.ok) {
            const logs = await res.json();
            const list = document.getElementById('activity-logs');
            list.innerHTML = "";
            if(!logs || logs.length === 0) {
                list.innerHTML = "<li>No activity found.</li>";
                return;
            }
            logs.forEach(log => {
                list.innerHTML += `<li>
                    <span><span style="color:var(--primary)">></span> ${log[1]}</span>
                    <span class="log-time">${new Date(log[2]).toLocaleString()}</span>
                </li>`;
            });
        }
    } catch (e) { console.error(e); }
}

async function loadAdminConsole() {
    try {
        const res = await authFetch('/api/admin/system');
        if(res.ok) {
            const data = await res.json();
            
            const uTbody = document.getElementById('admin-users-list');
            uTbody.innerHTML = "";
            data.users.forEach(u => {
                uTbody.innerHTML += `<tr>
                    <td>${u.username}</td>
                    <td><code style="${u.role==='admin'?'color:var(--primary)':''}">${u.role.toUpperCase()}</code></td>
                    <td class="log-time">${new Date(u.joined).toLocaleDateString()}</td>
                </tr>`;
            });
            
            const lList = document.getElementById('admin-activity-logs');
            lList.innerHTML = "";
            data.logs.forEach(log => {
                lList.innerHTML += `<li>
                    <span><strong style="color:var(--secondary)">[${log[0]}]</strong> ${log[1]}</span>
                    <span class="log-time">${new Date(log[2]).toLocaleString()}</span>
                </li>`;
            });
        }
    } catch (e) { console.error("Admin fetch failed."); }
}
