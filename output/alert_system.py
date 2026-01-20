"""
Module for generating and sending real-time alerts based on biotech data events.
Alerts can be triggered by FDA decisions, trial updates, stock movements, or analytic findings.
"""

import logging
import json
import smtplib
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Union
import requests
import pandas as pd
import time

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class AlertSystem:
    """Generates and sends real-time alerts for biotech events."""
    
    def __init__(self, config_path: str = None):
        """Initialize the alert system.
        
        Args:
            config_path: Path to configuration file
        """
        self.config = self._load_config(config_path)
        
        # Initialize alert history
        self.alert_history = []
        
        # Define alert types and their importance levels
        self.alert_levels = {
            "fda_approval": 10,          # Highest importance
            "fda_rejection": 10,
            "trial_results": 9,
            "endpoint_change": 8,
            "insider_selling": 7,
            "stock_movement": 6,
            "patent_expiration": 6,
            "risk_prediction": 5,
            "institutional_change": 4,
            "pipeline_update": 3,
            "news_sentiment": 2,
            "info": 1                     # Lowest importance
        }
    
    def _load_config(self, config_path: str) -> Dict:
        """Load configuration from a JSON file.
        
        Args:
            config_path: Path to configuration file
            
        Returns:
            Dictionary with configuration
        """
        default_config = {
            "email": {
                "enabled": False,
                "smtp_server": "smtp.gmail.com",
                "smtp_port": 587,
                "username": "",
                "password": "",
                "recipients": []
            },
            "sms": {
                "enabled": False,
                "service": "twilio",
                "account_sid": "",
                "auth_token": "",
                "from_number": "",
                "to_numbers": []
            },
            "webhook": {
                "enabled": False,
                "url": "",
                "headers": {}
            },
            "notification_levels": {
                "email": 5,            # Send email for level 5+ alerts
                "sms": 8,              # Send SMS for level 8+ alerts
                "webhook": 1,          # Send webhook for all alerts
                "console": 1           # Log to console for all alerts
            },
            "watchlist": {
                "companies": [],
                "drugs": [],
                "indications": []
            }
        }
        
        if config_path and os.path.exists(config_path):
            try:
                with open(config_path, 'r') as f:
                    config = json.load(f)
                    
                # Merge with default config (keep defaults for missing values)
                for key, value in default_config.items():
                    if key not in config:
                        config[key] = value
                    elif isinstance(value, dict):
                        for subkey, subvalue in value.items():
                            if subkey not in config[key]:
                                config[key][subkey] = subvalue
                
                return config
            except Exception as e:
                logger.error(f"Error loading config from {config_path}: {str(e)}")
                return default_config
        
        return default_config
    
    def create_alert(self, alert_type: str, subject: str, message: str, data: Dict = None, importance_override: int = None) -> Dict:
        """Create a new alert.
        
        Args:
            alert_type: Type of alert (see self.alert_levels for options)
            subject: Subject line for the alert
            message: Alert message
            data: Additional data for the alert
            importance_override: Override the default importance level
            
        Returns:
            Dictionary with alert details
        """
        # Check if alert type is valid
        if alert_type not in self.alert_levels and importance_override is None:
            logger.warning(f"Unknown alert type: {alert_type}. Using 'info' level.")
            alert_type = "info"
        
        # Get importance level
        importance = importance_override if importance_override is not None else self.alert_levels.get(alert_type, 1)
        
        # Create alert object
        alert = {
            "id": str(int(time.time() * 1000)),  # Timestamp as ID
            "timestamp": datetime.now().isoformat(),
            "type": alert_type,
            "importance": importance,
            "subject": subject,
            "message": message,
            "data": data or {}
        }
        
        # Add to history
        self.alert_history.append(alert)
        
        # Log alert
        if importance >= self.config["notification_levels"].get("console", 1):
            logger.info(f"ALERT [{alert_type.upper()}]: {subject}")
        
        # Send notifications based on importance
        self._send_notifications(alert)
        
        return alert
    
    def _send_notifications(self, alert: Dict) -> None:
        """Send notifications for an alert based on its importance.
        
        Args:
            alert: Alert dictionary
        """
        importance = alert.get("importance", 1)
        
        # Send email if enabled and importance meets threshold
        if self.config["email"]["enabled"] and importance >= self.config["notification_levels"].get("email", 5):
            self._send_email(alert)
        
        # Send SMS if enabled and importance meets threshold
        if self.config["sms"]["enabled"] and importance >= self.config["notification_levels"].get("sms", 8):
            self._send_sms(alert)
        
        # Send webhook if enabled and importance meets threshold
        if self.config["webhook"]["enabled"] and importance >= self.config["notification_levels"].get("webhook", 1):
            self._send_webhook(alert)
    
    def _send_email(self, alert: Dict) -> bool:
        """Send an email notification.
        
        Args:
            alert: Alert dictionary
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Create email
            msg = MIMEMultipart()
            msg['From'] = self.config["email"]["username"]
            msg['To'] = ", ".join(self.config["email"]["recipients"])
            msg['Subject'] = f"BIOTECH ALERT: {alert['subject']}"
            
            # Create email body
            body = f"""
<html>
<body>
<h2>{alert['type'].upper()} ALERT</h2>
<p><strong>{alert['subject']}</strong></p>
<p>{alert['message']}</p>
<hr>
<h3>Additional Data:</h3>
<pre>{json.dumps(alert['data'], indent=2)}</pre>
<hr>
<p><em>Generated by Biotech Evaluation Tool at {alert['timestamp']}</em></p>
</body>
</html>
"""
            msg.attach(MIMEText(body, 'html'))
            
            # Connect to server and send email
            server = smtplib.SMTP(self.config["email"]["smtp_server"], self.config["email"]["smtp_port"])
            server.starttls()
            server.login(self.config["email"]["username"], self.config["email"]["password"])
            server.send_message(msg)
            server.quit()
            
            logger.info(f"Email alert sent: {alert['subject']}")
            return True
            
        except Exception as e:
            logger.error(f"Error sending email alert: {str(e)}")
            return False
    
    def _send_sms(self, alert: Dict) -> bool:
        """Send an SMS notification.
        
        Args:
            alert: Alert dictionary
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Check if using Twilio
            if self.config["sms"]["service"] == "twilio":
                # Twilio would require the twilio package
                # In a real implementation, this would use:
                # from twilio.rest import Client
                
                # For this example, we'll just log the SMS content
                message_text = f"{alert['type'].upper()}: {alert['subject']} - {alert['message']}"
                
                logger.info(f"Would send SMS via Twilio: {message_text}")
                logger.info(f"To: {', '.join(self.config['sms']['to_numbers'])}")
                
                return True
            else:
                logger.warning(f"Unsupported SMS service: {self.config['sms']['service']}")
                return False
                
        except Exception as e:
            logger.error(f"Error sending SMS alert: {str(e)}")
            return False
    
    def _send_webhook(self, alert: Dict) -> bool:
        """Send a webhook notification.
        
        Args:
            alert: Alert dictionary
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Prepare payload
            payload = {
                "id": alert["id"],
                "timestamp": alert["timestamp"],
                "type": alert["type"],
                "importance": alert["importance"],
                "subject": alert["subject"],
                "message": alert["message"],
                "data": alert["data"]
            }
            
            # Send webhook
            response = requests.post(
                self.config["webhook"]["url"],
                headers=self.config["webhook"]["headers"],
                json=payload
            )
            
            if response.status_code >= 200 and response.status_code < 300:
                logger.info(f"Webhook alert sent: {alert['subject']}")
                return True
            else:
                logger.warning(f"Webhook returned status {response.status_code}: {response.text}")
                return False
                
        except Exception as e:
            logger.error(f"Error sending webhook alert: {str(e)}")
            return False
    
    def get_recent_alerts(self, limit: int = 10, min_importance: int = 1, alert_type: str = None) -> List[Dict]:
        """Get recent alerts, optionally filtered.
        
        Args:
            limit: Maximum number of alerts to return
            min_importance: Minimum importance level
            alert_type: Filter by alert type
            
        Returns:
            List of alert dictionaries
        """
        # Filter alerts
        filtered = []
        for alert in reversed(self.alert_history):  # Latest first
            if min_importance is not None and alert["importance"] < min_importance:
                continue
                
            if alert_type is not None and alert["type"] != alert_type:
                continue
                
            filtered.append(alert)
            
            if len(filtered) >= limit:
                break
        
        return filtered
    
    def create_fda_decision_alert(self, ticker: str, drug_name: str, decision: str, details: Dict) -> Dict:
        """Create an alert for an FDA decision.
        
        Args:
            ticker: Company stock ticker
            drug_name: Name of the drug
            decision: Decision type (approval, rejection, delay)
            details: Additional details
            
        Returns:
            Alert dictionary
        """
        alert_type = "fda_approval" if decision.lower() == "approval" else "fda_rejection"
        
        subject = f"FDA {decision.upper()} for {ticker}: {drug_name}"
        
        message = f"The FDA has {decision.lower()}d {drug_name} for {ticker}."
        if "indication" in details:
            message += f" Indication: {details['indication']}."
        
        data = {
            "ticker": ticker,
            "drug_name": drug_name,
            "decision": decision,
            **details
        }
        
        return self.create_alert(alert_type, subject, message, data)
    
    def create_trial_results_alert(self, ticker: str, drug_name: str, phase: str, outcome: str, details: Dict) -> Dict:
        """Create an alert for clinical trial results.
        
        Args:
            ticker: Company stock ticker
            drug_name: Name of the drug
            phase: Trial phase (1, 2, 3)
            outcome: Outcome (positive, negative, mixed)
            details: Additional details
            
        Returns:
            Alert dictionary
        """
        subject = f"{ticker} {phase.upper()} TRIAL RESULTS ({outcome.upper()}): {drug_name}"
        
        message = f"{ticker} reports {outcome} results from Phase {phase} trial of {drug_name}."
        if "p_value" in details:
            message += f" P-value: {details['p_value']}."
        if "endpoint" in details:
            message += f" Primary endpoint: {details['endpoint']}."
        
        data = {
            "ticker": ticker,
            "drug_name": drug_name,
            "phase": phase,
            "outcome": outcome,
            **details
        }
        
        return self.create_alert("trial_results", subject, message, data)
    
    def create_endpoint_change_alert(self, ticker: str, nct_id: str, changes: Dict) -> Dict:
        """Create an alert for endpoint changes in a clinical trial.
        
        Args:
            ticker: Company stock ticker
            nct_id: ClinicalTrials.gov identifier
            changes: Endpoint changes
            
        Returns:
            Alert dictionary
        """
        subject = f"ENDPOINT CHANGE DETECTED: {ticker} Trial {nct_id}"
        
        message = f"Detected changes to clinical trial endpoints for {ticker} trial {nct_id}."
        if "primary_changed" in changes and changes["primary_changed"]:
            message += " Primary endpoint has been modified."
        
        data = {
            "ticker": ticker,
            "nct_id": nct_id,
            **changes
        }
        
        return self.create_alert("endpoint_change", subject, message, data)
    
    def create_insider_trading_alert(self, ticker: str, activity: Dict) -> Dict:
        """Create an alert for unusual insider trading.
        
        Args:
            ticker: Company stock ticker
            activity: Insider trading activity
            
        Returns:
            Alert dictionary
        """
        subject = f"INSIDER ACTIVITY: {ticker} ({activity['activity_type'].upper()})"
        
        message = f"Detected {activity['activity_type']} by insiders at {ticker}."
        if "total_value" in activity:
            message += f" Total value: ${activity['total_value']:,.2f}."
        if "insiders" in activity:
            message += f" Insiders involved: {', '.join(activity['insiders'])}."
        
        data = {
            "ticker": ticker,
            **activity
        }
        
        return self.create_alert("insider_selling", subject, message, data)
    
    def create_stock_movement_alert(self, ticker: str, percent_change: float, volume_ratio: float) -> Dict:
        """Create an alert for unusual stock movement.
        
        Args:
            ticker: Company stock ticker
            percent_change: Percentage change in stock price
            volume_ratio: Ratio of current volume to average
            
        Returns:
            Alert dictionary
        """
        direction = "UP" if percent_change > 0 else "DOWN"
        subject = f"STOCK MOVEMENT: {ticker} {direction} {abs(percent_change):.2f}%"
        
        message = f"{ticker} is {direction.lower()} {abs(percent_change):.2f}% with {volume_ratio:.1f}x normal volume."
        
        data = {
            "ticker": ticker,
            "percent_change": percent_change,
            "volume_ratio": volume_ratio,
            "timestamp": datetime.now().isoformat()
        }
        
        # Higher importance for bigger moves
        importance_override = None
        if abs(percent_change) > 20:
            importance_override = 9
        elif abs(percent_change) > 10:
            importance_override = 8
        elif abs(percent_change) > 5:
            importance_override = 7
        
        return self.create_alert("stock_movement", subject, message, data, importance_override)
    
    def create_side_effect_risk_alert(self, ticker: str, drug_name: str, risks: Dict) -> Dict:
        """Create an alert for predicted side effect risks.
        
        Args:
            ticker: Company stock ticker
            drug_name: Name of the drug
            risks: Side effect risk information
            
        Returns:
            Alert dictionary
        """
        risk_level = risks.get("level", "Unknown")
        subject = f"SIDE EFFECT RISK ({risk_level.upper()}): {ticker} {drug_name}"
        
        message = f"Predicted {risk_level.lower()} side effect risk for {drug_name} ({ticker})."
        if "primary_concerns" in risks and risks["primary_concerns"]:
            message += f" Primary concerns: {', '.join(risks['primary_concerns'])}."
        
        data = {
            "ticker": ticker,
            "drug_name": drug_name,
            **risks
        }
        
        # Higher importance for higher risk levels
        importance_override = None
        if risk_level.lower() == "high":
            importance_override = 8
        elif risk_level.lower() == "medium":
            importance_override = 6
        
        return self.create_alert("risk_prediction", subject, message, data, importance_override)
    
    def create_patent_expiration_alert(self, ticker: str, drug_name: str, expiration_date: str, details: Dict = None) -> Dict:
        """Create an alert for upcoming patent expiration.
        
        Args:
            ticker: Company stock ticker
            drug_name: Name of the drug
            expiration_date: Patent expiration date
            details: Additional details
            
        Returns:
            Alert dictionary
        """
        subject = f"PATENT EXPIRATION: {ticker} {drug_name} on {expiration_date}"
        
        message = f"Patent for {drug_name} ({ticker}) expires on {expiration_date}."
        if details and "annual_sales" in details:
            message += f" Annual sales: ${details['annual_sales']:,.2f}."
        
        data = {
            "ticker": ticker,
            "drug_name": drug_name,
            "expiration_date": expiration_date,
            **(details or {})
        }
        
        return self.create_alert("patent_expiration", subject, message, data)
    
    def create_institutional_holding_alert(self, ticker: str, institution: str, action: str, shares: int, details: Dict = None) -> Dict:
        """Create an alert for institutional holding changes.
        
        Args:
            ticker: Company stock ticker
            institution: Name of the institution
            action: Action taken (bought, sold)
            shares: Number of shares
            details: Additional details
            
        Returns:
            Alert dictionary
        """
        subject = f"INSTITUTIONAL {action.upper()}: {institution} {action} {ticker}"
        
        message = f"{institution} {action} {shares:,} shares of {ticker}."
        if details and "percent_of_float" in details:
            message += f" {details['percent_of_float']:.2f}% of float."
        
        data = {
            "ticker": ticker,
            "institution": institution,
            "action": action,
            "shares": shares,
            **(details or {})
        }
        
        return self.create_alert("institutional_change", subject, message, data)
    
    def create_news_sentiment_alert(self, ticker: str, sentiment: str, score: float, articles: List[Dict]) -> Dict:
        """Create an alert for news sentiment changes.
        
        Args:
            ticker: Company stock ticker
            sentiment: Sentiment (positive, negative, neutral)
            score: Sentiment score
            articles: List of news articles
            
        Returns:
            Alert dictionary
        """
        subject = f"NEWS SENTIMENT ({sentiment.upper()}): {ticker}"
        
        message = f"{ticker} has {sentiment} news sentiment (score: {score:.2f})."
        if articles:
            message += f" Based on {len(articles)} recent articles."
        
        data = {
            "ticker": ticker,
            "sentiment": sentiment,
            "score": score,
            "articles": articles,
            "timestamp": datetime.now().isoformat()
        }
        
        # Higher importance for very negative sentiment
        importance_override = None
        if sentiment.lower() == "negative" and score < -0.5:
            importance_override = 7
        
        return self.create_alert("news_sentiment", subject, message, data, importance_override)
    
    def monitor_watchlist(self) -> List[Dict]:
        """Monitor watchlist for new events.
        
        Returns:
            List of new alerts
        """
        # This would integrate with other components to check for events
        # related to companies, drugs, and indications in the watchlist
        # For this example, we'll just return a placeholder
        
        logger.info("Monitoring watchlist for new events...")
        
        new_alerts = []
        
        # Example - in a real implementation, this would fetch actual data
        for ticker in self.config["watchlist"]["companies"]:
            # Check for any new events for this company
            # This is just a placeholder
            logger.info(f"Checking for events related to {ticker}...")
        
        return new_alerts

# Example usage
if __name__ == "__main__":
    # Initialize alert system
    alert_system = AlertSystem()
    
    # Create example alerts
    alert_system.create_fda_decision_alert(
        ticker="BIIB",
        drug_name="Aducanumab",
        decision="approval",
        details={"indication": "Alzheimer's disease", "advisory_committee": "negative vote"}
    )
    
    alert_system.create_trial_results_alert(
        ticker="MRNA",
        drug_name="mRNA-1273",
        phase="3",
        outcome="positive",
        details={"p_value": 0.001, "efficacy": "94.5%", "endpoint": "COVID-19 prevention"}
    )
    
    alert_system.create_stock_movement_alert(
        ticker="REGN",
        percent_change=12.5,
        volume_ratio=3.2
    )
    
    # Get recent alerts
    recent_alerts = alert_system.get_recent_alerts(limit=5, min_importance=5)
    print(f"Recent high-importance alerts: {len(recent_alerts)}")
    for alert in recent_alerts:
        print(f" - {alert['subject']}")