# coders_end

Our project: Usage Guide.

Welcome to our project **<NAME-TO-BE>** (**<FULL-NAME-TO-BE>**) repository! This guide will help you navigate and utilize the Python scripts we've provided to explore the world of our work.

---

## Your Journey: A Quick Roadmap

1. **Clone This Repository!**
2. **Download the Dataset.**
3. **Install Dependencies.**
4. **Run & Visualize.**

---

## General Setup: Get Started

Get your environment ready.

### Step 1: Clone the Repository
Open your terminal or command prompt and run this command:

```bash
git clone https://github.com/fhpourhosseini/coders_end.git
cd coders_end
```

### Step 2: Download the <DATASET_NAME> Dataset
* Make sure you have downloaded the actual `<DATASET_NAME>` dataset.
* Keep the `<OUR_LABELS>` files in a readily accessible location.
* **Important:** You'll need to point our scripts to the specific object `<OUR_LABELS>` files you want to `<visualize>`.

---

## Data Structure

Each `<OUR_LABELS>` file is a piece of information, organized into a structured variable containing:
* `<TO-DO>`

---

## Python Power-Up

Our Python scripts are located in the `<directory-name>` directory. Get ready to import and explore!

### Step 1: Set Up Your Python Playground
Use a virtual environment to keep your project dependencies clean and tidy.

```bash
# Navigate into <directory-name> directory
cd <directory-name>

# Create a virtual environment
python -m venv venv

# Activate your new environment!
# On macOS/Linux:
source venv/bin/activate

# On Windows:
.\venv\Scripts\activate
```
*You'll see `(venv)` appear in your terminal prompt, indicating your environment is active.*

### Step 2: Install Essential Libraries
Use the provided `requirements.txt` file which contains everything you need.

```text
# <directory-name>/requirements.txt
numpy
scipy
<TBC>
```

With your virtual environment active, simply run:
```bash
pip install -r requirements.txt
```

**Ready.**
## Graphical User Interface (GUI)

The graphical user interface was developed using **Streamlit** and provides an interactive environment for operating the wildfire risk analysis application. It connects the user with the FastAPI backend and the Airflow data pipeline.

### 1. User Management and Login

The application provides login and user registration functionality.

- Registration of a new user account with a username and password.
![register](images/wildfire_registry.jpg)
- Login using existing credentials.
![login](images/wildfire_login.jpg)
- Authentication through the FastAPI backend.
- Management of user sessions using Streamlit Session State.
- Securing backend requests with JWT tokens.
- Logout via the navigation sidebar.


### 2. Dashboard – Current Analysis

The dashboard is the application's central user interface.

Users can switch between two views:

- **Current Analysis:** \( **Aktuelle Analyse**) Start a new wildfire risk analysis for a selected Austrian federal state.
- **My History:** \( **Meine Historie**)View previously completed analyses associated with the logged-in user.

After selecting a federal state\( Bundesland) , the user can start the analysis by clicking a button.
![user input](images/wildfire_dashboard1.png)

The GUI sends the request, including the JWT token, to the FastAPI backend. The backend initiates the corresponding Airflow DAG.

While the analysis is being processed, the GUI regularly retrieves the job status through the FastAPI interface. It displays the current processing status and indicates whether the analysis has completed successfully or encountered an error.

### 3. Displaying Analysis Results

Once the analysis is complete, the calculated wildfire probabilities are retrieved from the database through the FastAPI interface and displayed in the dashboard.


Two display options are available:

- **Table View:**  \( **Tabelle**) Displays the analysis results together with geographical information and AI-generated wildfire probabilities.
![table](images/wildfire_dashboard1_tbl.jpg)
- **Interactive Map View:**  \( **Interaktive Karte**) Displays the analysed municipalities geographically using their coordinates.
![map](images/widlfire_dashboard1_map.jpg)

The table view provides additional functionality:

- Individual selection of the columns to be displayed.
- Display of the federal state, municipality, geographical coordinates, wildfire probability and creation timestamp.
- Export of the displayed results as CSV or Excel files.
- Full-screen mode for an expanded view of the results.

### 4. Analysis History

Under **My History** \(**Meine Historie**), logged-in users can retrieve their previous analysis results.
![my history](images/wildfire_dashboard1_history.jpg)

The results are loaded from the PostgreSQL database through the FastAPI backend and filtered by user. This allows users to view their current analysis separately from their previous results.

### 5. Detailed View

An additional page can be accessed through the navigation menu. It provides a separate view for displaying more detailed analysis results and complements the main dashboard.
![details](images/wildfire_dashboard2_details.jpg)

### Technical Implementation

- **Frontend:** Streamlit
- **Backend Communication:** REST API with FastAPI
- **Authentication:** JWT (JSON Web Token)
- **Database Access:** Through the FastAPI backend
- **Database:** PostgreSQL
- **Pipeline Orchestration:** Airflow REST API via the backend
- **Data Presentation:** Pandas, Streamlit DataFrame and map visualisation
- **Data Export:** CSV and Excel
