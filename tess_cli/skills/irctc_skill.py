import json
import time
from tess_cli.skills.base_skill import BaseSkill
from tess_cli.core.logger import setup_logger

logger = setup_logger("IRCTCSkill")

class IRCTCSkill(BaseSkill):
    """
    IRCTC Ticket Booking Automation Skill.
    Uses the custom tess_browser webview to navigate, search trains, and fill passenger details.
    """
    name = "IRCTCSkill"
    description = "Automates train searching and passenger details on IRCTC via the browser portal."
    intents = ["irctc_op"]

    def execute(self, action_data: dict, context: dict) -> str:
        sub_action = action_data.get("sub_action")
        dom = context["components"].get("dom_controller")
        if not dom:
            from tess_cli.core.dom_controller import DOMController
            dom = DOMController()
            context["components"]["dom_controller"] = dom

        if sub_action == "navigate":
            logger.info("Navigating to IRCTC homepage...")
            dom.open("https://www.irctc.co.in/nget/train-search")
            return (
                "Successfully opened IRCTC homepage. "
                "Please log in manually, solve the CAPTCHA, and then ask me to search for your train."
            )

        elif sub_action == "search":
            source = action_data.get("source")
            destination = action_data.get("destination")
            date = action_data.get("date")

            if not all([source, destination, date]):
                return "Error: Missing source, destination, or date for train search."

            logger.info(f"Searching trains: {source} -> {destination} on {date}")
            
            # JS execution to automate inputs on IRCTC search form
            search_js = f"""
            (async () => {{
                function waitMs(ms) {{ return new Promise(r => setTimeout(r, ms)); }}
                
                // 1. Fill From Station
                let fromInput = document.querySelector('p-autocomplete[id="origin"] input') || 
                                document.querySelector('p-autocomplete[formcontrolname="fromStation"] input') ||
                                document.querySelector('input[placeholder*="From"]');
                if (!fromInput) throw new Error("Could not find From station input");
                fromInput.focus();
                fromInput.value = '';
                await waitMs(100);
                fromInput.value = {json.dumps(source)};
                fromInput.dispatchEvent(new Event('input', {{ bubbles: true }}));
                fromInput.dispatchEvent(new Event('change', {{ bubbles: true }}));
                await waitMs(1500);
                
                let items = document.querySelectorAll('.ui-autocomplete-items li, .ui-menu-item');
                if (items.length > 0) {{
                    items[0].click();
                }} else {{
                    fromInput.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Enter', bubbles: true }}));
                }}
                await waitMs(800);

                // 2. Fill To Station
                let toInput = document.querySelector('p-autocomplete[id="destination"] input') || 
                              document.querySelector('p-autocomplete[formcontrolname="toStation"] input') ||
                              document.querySelector('input[placeholder*="To"]');
                if (!toInput) throw new Error("Could not find To station input");
                toInput.focus();
                toInput.value = '';
                await waitMs(100);
                toInput.value = {json.dumps(destination)};
                toInput.dispatchEvent(new Event('input', {{ bubbles: true }}));
                toInput.dispatchEvent(new Event('change', {{ bubbles: true }}));
                await waitMs(1500);
                
                items = document.querySelectorAll('.ui-autocomplete-items li, .ui-menu-item');
                if (items.length > 0) {{
                    items[0].click();
                }} else {{
                    toInput.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Enter', bubbles: true }}));
                }}
                await waitMs(800);

                // 3. Fill Journey Date
                let dateInput = document.querySelector('p-calendar[formcontrolname="journeyDate"] input') ||
                                document.querySelector('p-calendar input') ||
                                document.querySelector('input[placeholder*="Date"]');
                if (!dateInput) throw new Error("Could not find journey date input");
                dateInput.focus();
                dateInput.select();
                await waitMs(100);
                dateInput.value = {json.dumps(date)};
                dateInput.dispatchEvent(new Event('input', {{ bubbles: true }}));
                dateInput.dispatchEvent(new Event('change', {{ bubbles: true }}));
                dateInput.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Enter', bubbles: true }}));
                await waitMs(500);
                
                // Click body to dismiss datepicker overlay
                document.body.click();
                await waitMs(500);

                // 4. Click Search
                let searchBtn = document.querySelector('button[type="submit"]') || 
                                document.querySelector('button[label="Find Trains"]') ||
                                document.querySelector('.search_btn');
                if (!searchBtn) throw new Error("Could not find search button");
                searchBtn.click();
                return "Search query submitted on page.";
            }})()
            """
            try:
                result = dom.evaluate(search_js)
                return f"Successfully filled search criteria and clicked Find Trains. Details: {result}"
            except Exception as e:
                logger.error(f"Search failed: {e}")
                return f"Failed to automate train search: {e}"

        elif sub_action == "fill_passengers":
            passengers = action_data.get("passengers")
            if not passengers:
                return "Error: No passenger list provided for booking."

            logger.info(f"Filling details for {len(passengers)} passengers...")
            
            fill_js = f"""
            (async () => {{
                function waitMs(ms) {{ return new Promise(r => setTimeout(r, ms)); }}
                const passengers = {json.dumps(passengers)};
                
                // Wait for passengers form to be visible
                let nameInputs = document.querySelectorAll('input[placeholder="Passenger Name"]');
                if (nameInputs.length === 0) {{
                    // Try waiting a bit more
                    await waitMs(1000);
                    nameInputs = document.querySelectorAll('input[placeholder="Passenger Name"]');
                }}
                
                if (nameInputs.length === 0) {{
                    throw new Error("Passenger details form not loaded or visible yet.");
                }}

                for (let i = 0; i < passengers.length; i++) {{
                    const p = passengers[i];
                    
                    // Click "+ Add Passenger" if we need more input rows
                    if (i > 0) {{
                        let addBtn = Array.from(document.querySelectorAll('span, a')).find(el => 
                            el.innerText.includes("Add Passenger") || el.textContent.includes("+ Add Passenger")
                        );
                        if (addBtn) {{
                            addBtn.click();
                            await waitMs(500);
                        }}
                    }}

                    // Re-query inputs in case DOM refreshed
                    let rows = document.querySelectorAll('app-passenger, .ui-panel-content, tr.ng-star-inserted');
                    // Find name input, age input, gender select, berth select in the current passenger index
                    let names = document.querySelectorAll('input[placeholder="Passenger Name"], input[formcontrolname="passengerName"]');
                    let ages = document.querySelectorAll('input[placeholder="Age"], input[formcontrolname="passengerAge"]');
                    let genders = document.querySelectorAll('select[formcontrolname="passengerGender"]');
                    let berths = document.querySelectorAll('select[formcontrolname="passengerBerthChoice"]');

                    if (names[i]) {{
                        names[i].focus();
                        names[i].value = p.name;
                        names[i].dispatchEvent(new Event('input', {{ bubbles: true }}));
                        await waitMs(100);
                    }}
                    if (ages[i] && p.age) {{
                        ages[i].focus();
                        ages[i].value = p.age.toString();
                        ages[i].dispatchEvent(new Event('input', {{ bubbles: true }}));
                        await waitMs(100);
                    }}
                    if (genders[i] && p.gender) {{
                        let gVal = p.gender.substring(0, 1).toUpperCase(); // M or F or T
                        genders[i].value = gVal;
                        genders[i].dispatchEvent(new Event('change', {{ bubbles: true }}));
                        await waitMs(100);
                    }}
                    if (berths[i] && p.berth) {{
                        berths[i].value = p.berth;
                        berths[i].dispatchEvent(new Event('change', {{ bubbles: true }}));
                        await waitMs(100);
                    }}
                }}

                // Select Pay through BHIM/UPI
                let upiRadio = Array.from(document.querySelectorAll('p-radiobutton')).find(el => 
                    el.innerText.includes("UPI") || el.textContent.includes("BHIM/UPI")
                );
                if (upiRadio) {{
                    let radioInput = upiRadio.querySelector('input, .ui-radiobutton-box');
                    if (radioInput) radioInput.click();
                    await waitMs(200);
                }}

                // Click Continue
                let continueBtn = Array.from(document.querySelectorAll('button')).find(el => 
                    el.innerText.includes("Continue") || el.textContent.includes("Continue")
                );
                if (continueBtn) {{
                    continueBtn.click();
                }}

                return "Passenger details filled successfully. Payment selected.";
            }})()
            """
            try:
                result = dom.evaluate(fill_js)
                return (
                    f"Passenger details filled successfully: {result}. "
                    "Please solve the Review CAPTCHA on your screen and complete the payment manually."
                )
            except Exception as e:
                logger.error(f"Passenger fill failed: {e}")
                return f"Failed to fill passenger details: {e}"

        else:
            return f"Error: Unknown IRCTC sub_action '{sub_action}'."
