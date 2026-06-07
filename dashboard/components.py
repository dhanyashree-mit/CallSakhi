import pandas as pd
import plotly.express as px
import streamlit as st

def render_kpis(data):
    """Render the top row KPI cards using custom HTML/CSS for premium styling."""
    if "error" in data:
        st.error("Could not fetch KPIs")
        return
        
    total_calls = data.get("total_calls", 0)
    students = data.get("students_helped", 0)
    hours = data.get("total_hours", 0)

    # We use Streamlit columns to layout our custom HTML cards
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.markdown(f'''
        <div class="kpi-card kpi-cyan">
            <div class="kpi-icon">
                <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="url(#cyanPinkGrad)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                    <defs>
                        <linearGradient id="cyanPinkGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                            <stop offset="0%" stop-color="#00f2fe" />
                            <stop offset="100%" stop-color="#f472b6" />
                        </linearGradient>
                    </defs>
                    <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"></path>
                </svg>
            </div>
            <div class="kpi-title">Total Calls</div>
            <div class="kpi-value">{total_calls}</div>
        </div>
        ''', unsafe_allow_html=True)
        
    with col2:
        st.markdown(f'''
        <div class="kpi-card kpi-amber">
            <div class="kpi-icon">
                <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="url(#amberGoldGrad)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                    <defs>
                        <linearGradient id="amberGoldGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                            <stop offset="0%" stop-color="#fbbf24" />
                            <stop offset="100%" stop-color="#f97316" />
                        </linearGradient>
                    </defs>
                    <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path>
                    <circle cx="9" cy="7" r="4"></circle>
                    <path d="M23 21v-2a4 4 0 0 0-3-3.87"></path>
                    <path d="M16 3.13a4 4 0 0 1 0 7.75"></path>
                </svg>
            </div>
            <div class="kpi-title">Students Helped</div>
            <div class="kpi-value">{students}</div>
        </div>
        ''', unsafe_allow_html=True)
        
    with col3:
        st.markdown(f'''
        <div class="kpi-card kpi-purple">
            <div class="kpi-icon">
                <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="url(#purpleGrad)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                    <defs>
                        <linearGradient id="purpleGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                            <stop offset="0%" stop-color="#c084fc" />
                            <stop offset="100%" stop-color="#7c3aed" />
                        </linearGradient>
                    </defs>
                    <circle cx="12" cy="12" r="10"></circle>
                    <polyline points="12 6 12 12 16 14"></polyline>
                </svg>
            </div>
            <div class="kpi-title">Learning Hours</div>
            <div class="kpi-value">{hours}h</div>
        </div>
        ''', unsafe_allow_html=True)

def render_chapter_performance(data):
    """Render a horizontal bar chart for chapter accuracy."""
    if not data or "error" in data:
        st.info("No chapter data available.")
        return
        
    df = pd.DataFrame(data)
    if df.empty:
        return
        
    # Sort by accuracy so the chart looks nice
    df = df.sort_values(by='avg_accuracy', ascending=True)
    
    # Create horizontal bar chart
    fig = px.bar(
        df,
        x='avg_accuracy',
        y='_id',
        orientation='h',
        text='avg_accuracy',
        color='avg_accuracy',
        color_continuous_scale=[(0, '#f43f5e'), (0.5, '#f59e0b'), (1, '#10b981')] # Pink-Red to Yellow to Green
    )
    
    fig.update_traces(
        texttemplate='%{text:.0f}%', 
        textposition='outside',
        marker_line_width=0,
        textfont=dict(color='#F9FAFB', size=13, family="Outfit"),
        cliponaxis=False
    )
    
    # Workaround for Plotly hiding text on exactly 0-width bars
    for i, row in df.iterrows():
        if row['avg_accuracy'] == 0:
            fig.add_annotation(
                x=4, # Position slightly to the right of the y-axis
                y=row['_id'],
                text="0%",
                showarrow=False,
                font=dict(color='#F9FAFB', size=13, family="Outfit")
            )
            
    fig.update_layout(
        title=dict(
            text="🎯 % Quiz Accuracy by Chapter",
            font=dict(color="#c084fc", size=18, family="Outfit"),
            x=0,
            y=0.98
        ),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font_color="#CBD5E1",
        font_family="Outfit",
        coloraxis_showscale=False,
        margin=dict(l=220, r=45, t=50, b=10),
        xaxis=dict(
            title="",
            range=[0, 100],
            tickvals=[0, 20, 40, 60, 80, 100], # Force clear ticks
            gridcolor='rgba(255, 255, 255, 0.05)',
            zerolinecolor='rgba(255, 255, 255, 0.1)',
            tickfont=dict(size=12, color="#CBD5E1")
        ),
        yaxis=dict(
            title="",
            gridcolor='rgba(255, 255, 255, 0.0)',
            tickfont=dict(size=11, color="#F9FAFB")
        ),
        height=380
    )
    
    st.plotly_chart(fig, use_container_width=True)

def render_live_monitor(data):
    """Render the live monitor table."""
    if not data or "error" in data:
        st.markdown('''
        <div class="dashboard-panel panel-cyan">
            <h3 style="color: #22d3ee; font-size: 1.25rem; margin-top: 0; margin-bottom: 1.2rem; display: flex; align-items: center; gap: 8px;">
                📡 Live Mission Monitor
            </h3>
            <div class="table-container">
                <p style="color: #cbd5e1; font-style: italic;">Waiting for live incoming calls...</p>
            </div>
        </div>
        ''', unsafe_allow_html=True)
        return
        
    df = pd.DataFrame(data)
    if df.empty:
        st.markdown('''
        <div class="dashboard-panel panel-cyan">
            <h3 style="color: #22d3ee; font-size: 1.25rem; margin-top: 0; margin-bottom: 1.2rem; display: flex; align-items: center; gap: 8px;">
                📡 Live Mission Monitor
            </h3>
            <div class="table-container">
                <p style="color: #cbd5e1; font-style: italic;">No active missions.</p>
            </div>
        </div>
        ''', unsafe_allow_html=True)
        return
        
    # Format the dataframe for display
    df['duration_seconds'] = df['duration_seconds'].apply(lambda x: f"{x}s")
    
    if 'timestamp' in df.columns:
        dt = pd.to_datetime(df['timestamp'])
        try:
            dt = dt.dt.tz_convert('Asia/Kolkata')
        except TypeError:
            # If naive (no timezone info), assume UTC and convert to Asia/Kolkata
            dt = dt.dt.tz_localize('UTC').dt.tz_convert('Asia/Kolkata')
        df['Date'] = dt.dt.strftime('%Y-%m-%d')
        df['Time'] = dt.dt.strftime('%H:%M:%S')
    else:
        df['Date'] = ""
        df['Time'] = ""
    
    # Rename columns for presentation
    df = df.rename(columns={
        "call_sid": "Session ID",
        "chapter": "Active Chapter",
        "duration_seconds": "Duration"
    })
    
    # Reorder and keep specific columns
    cols_to_keep = ["Session ID", "Date", "Active Chapter", "Duration", "Time"]
    cols_to_keep = [col for col in cols_to_keep if col in df.columns]
    df = df[cols_to_keep]
    
    # Render as custom HTML to apply our exact CSS styling
    html_table = df.to_html(classes='dataframe', index=False, border=0)
    
    full_html = f'''
    <div class="dashboard-panel panel-cyan">
        <h3 style="color: #22d3ee; font-size: 1.25rem; margin-top: 0; margin-bottom: 1.2rem; display: flex; align-items: center; gap: 8px;">
            📡 Live Mission Monitor
        </h3>
        <div class="table-container">
            {html_table}
        </div>
    </div>
    '''
    st.markdown(full_html, unsafe_allow_html=True)

def render_popularity_chart(data):
    """Render a horizontal bar chart for popular chapters by call volume."""
    if not data or "error" in data:
        st.info("No chapter data available.")
        return
        
    df = pd.DataFrame(data)
    if df.empty:
        return
        
    # Sort and take top 5 for neatness in small column space
    df = df.sort_values(by='calls', ascending=True).tail(5)
    df['_id'] = df['_id'].apply(lambda x: str(x).title())
    
    # Use color mapping to create a beautiful gradient
    fig = px.bar(
        df,
        x='calls',
        y='_id',
        orientation='h',
        text='calls',
        color='calls',
        color_continuous_scale=[(0, '#7c3aed'), (1, '#22d3ee')]  # Purple to Cyan glow
    )
    
    fig.update_traces(
        texttemplate='%{text}', 
        textposition='outside',
        marker_line_width=0,
        textfont=dict(color='#F9FAFB', size=11, family="Outfit"),
        cliponaxis=False
    )
    
    fig.update_layout(
        title=dict(
            text="📚 Top Chapters by Call Volume",
            font=dict(color="#22d3ee", size=15, family="Outfit"),
            x=0.01,
            y=0.98
        ),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font_color="#CBD5E1",
        font_family="Outfit",
        coloraxis_showscale=False,
        margin=dict(l=145, r=40, t=40, b=10),
        xaxis=dict(
            title="",
            showticklabels=False,
            gridcolor='rgba(255, 255, 255, 0.0)',
            zerolinecolor='rgba(255, 255, 255, 0.0)'
        ),
        yaxis=dict(
            title="",
            gridcolor='rgba(255, 255, 255, 0.0)',
            tickfont=dict(size=11, color="#F9FAFB")
        ),
        height=340
    )
    
    st.plotly_chart(fig, use_container_width=True)
