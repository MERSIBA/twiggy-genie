
import { useState } from "react";
import "./App.css";

const API = import.meta.env.VITE_API_URL || "http://127.0.0.1:8010";

// Fetch with timeout
async function fetchWithTimeout(url, options = {}, timeoutMs = 15000) {
  const controller = new AbortController();

  const timeout = setTimeout(() => {
    controller.abort();
  }, timeoutMs);

  try {
    return await fetch(url, {
      ...options,
      signal: controller.signal,
    });
  } catch (error) {
    if (error.name === "AbortError") {
      throw new Error(
        "Request timed out. Please check whether the backend is running."
      );
    }

    throw new Error(
      "Cannot connect to Twiggy Genie API. Please check the backend server and try again."
    );
  } finally {
    clearTimeout(timeout);
  }
}

export default function App() {
  const [profile, setProfile] = useState({
    diet: "veg",
    allergens: "peanut",
    city: "Hyderabad",
    budget: "3000",
    address: "",
  });

  const [token, setToken] = useState("");
  const [conversationId, setConversationId] = useState(null);

  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: "Hello! I'm Twiggy Genie, your AI food ordering assistant. Tell me what you'd like to eat today!",
    },
  ]);

  const [message, setMessage] = useState("");
  const [cart, setCart] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [connected, setConnected] = useState(false);

  // CREATE USER PROFILE
  async function login(event) {
    event.preventDefault();

    if (loading) return;

    setLoading(true);
    setError("");

    try {
      console.log("LOGIN BUDGET SENT:", Number(profile.budget));

      const response = await fetchWithTimeout(
        `${API}/api/eval/token`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            diet: profile.diet,
            allergens: profile.allergens
              .split(",")
              .map((item) => item.trim())
              .filter(Boolean),
            city: profile.city,
            budget: Number(profile.budget),
            address: profile.address,
          }),
        },
        15000
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Unable to create your profile."
        );
      }

      if (!data.token) {
        throw new Error(
          "The server did not return an authentication token."
        );
      }

      setToken(data.token);
      setConnected(true);

      setMessages((previous) => [
        ...previous,
        {
          role: "assistant",
          text: `Welcome! Your ${profile.diet} profile is ready. I'll help you find food in ${profile.city}.`,
        },
      ]);

    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  // REFRESH CART
  async function refreshCart() {
    if (!token) return;

    try {
      const response = await fetchWithTimeout(
        `${API}/cart`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        },
        15000
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Could not load your cart."
        );
      }

      setCart(data);
      setError("");

    } catch (err) {
      setError(err.message);
    }
  }

  // SEND MESSAGE TO AI ASSISTANT
  async function sendMessage(event) {
    event.preventDefault();

    const text = message.trim();

    if (!text || !token || loading) return;

    setMessages((previous) => [
      ...previous,
      {
        role: "user",
        text,
      },
    ]);

    setMessage("");
    setLoading(true);
    setError("");

    try {
      const response = await fetchWithTimeout(
        `${API}/api/chat`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({
            message: text,
            conversation_id: conversationId,
          }),
        },
        120000
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "The assistant could not process your request."
        );
      }

      setMessages((previous) => [
        ...previous,
        {
          role: "assistant",
          text: data.reply || "I couldn't generate a response.",
        },
      ]);

      if (data.conversation_id) {
        setConversationId(data.conversation_id);
      }

      await refreshCart();

    } catch (err) {
      setError(err.message);

      setMessages((previous) => [
        ...previous,
        {
          role: "assistant",
          text: "Sorry, I couldn't complete that request. Please try again.",
        },
      ]);

    } finally {
      setLoading(false);
    }
  }

  // LOGOUT
  function logout() {
    setToken("");
    setConversationId(null);
    setConnected(false);
    setCart(null);
    setError("");

    setMessages([
      {
        role: "assistant",
        text: "Hello! I'm Twiggy Genie. Let's find something delicious!",
      },
    ]);
  }

  const cartData = cart?.cart || cart;
  const cartItems = cartData?.items || [];

  return (
    <div className="app-shell">

      <header className="topbar">
        <div className="brand">
          <div className="brand-icon">✦</div>

          <div>
            <h1>Twiggy Genie</h1>
            <span>YOUR AI FOOD COMPANION</span>
          </div>
        </div>

        <div className="header-right">
          <span className={`connection ${connected ? "online" : ""}`}>
            <span className="status-dot"></span>
            {connected ? "Connected" : "Not connected"}
          </span>

          {connected && (
            <button
              className="logout-button"
              onClick={logout}
            >
              Sign out
            </button>
          )}
        </div>
      </header>

      <main className="main-layout">

        <section className="chat-section">

          <div className="welcome-banner">
            <div>
              <span className="eyebrow">
                THE FUTURE OF FOOD DELIVERY
              </span>

              <h2>
                Cravings meet <span>intelligence.</span>
              </h2>

              <p>
                Your personal AI assistant for discovering and ordering food.
              </p>
            </div>

            <div className="hero-symbol">✧</div>
          </div>

          {!connected && (
            <form
              className="profile-card"
              onSubmit={login}
            >
              <h3>Let's get to know your taste</h3>

              <p>
                Set up your food preferences to get started.
              </p>

              <label>
                Dietary preference

                <select
                  value={profile.diet}
                  onChange={(e) =>
                    setProfile({
                      ...profile,
                      diet: e.target.value,
                    })
                  }
                >
                  <option value="veg">Vegetarian</option>
                  <option value="jain">Jain</option>
                  <option value="eggetarian">Eggetarian</option>
                  <option value="nonveg">Non-vegetarian</option>
                </select>
              </label>

              <label>
                Allergens (comma separated)

                <input
                  value={profile.allergens}
                  onChange={(e) =>
                    setProfile({
                      ...profile,
                      allergens: e.target.value,
                    })
                  }
                  placeholder="e.g. peanut, dairy"
                />
              </label>

              <div className="form-row">
                <label>
                  City

                  <input
                    value={profile.city}
                    onChange={(e) =>
                      setProfile({
                        ...profile,
                        city: e.target.value,
                      })
                    }
                    required
                  />
                </label>

                <label>
                  Budget (₹)

                  <input
                    type="number"
                    min="1"
                    value={profile.budget}
                    onChange={(e) =>
                      setProfile({
                        ...profile,
                        budget: e.target.value,
                      })
                    }
                    required
                  />
                </label>
              </div>

              <label>
                Delivery address

                <input
                  type="text"
                  value={profile.address}
                  onChange={(e) =>
                    setProfile({
                      ...profile,
                      address: e.target.value,
                    })
                  }
                  placeholder="House number, street, area, Hyderabad"
                  minLength={5}
                  required
                />
              </label>

              <button
                type="submit"
                className="primary-button"
                disabled={loading}
              >
                {loading ? "Setting up..." : "Start ordering →"}
              </button>

              {loading && (
                <p className="typing">
                  Connecting to Twiggy Genie...
                </p>
              )}

              {error && (
                <p className="error-message">{error}</p>
              )}
            </form>
          )}

          <div className="chat-card">

            <div className="chat-heading">
              <div className="genie-avatar">✦</div>

              <div>
                <h3>Genie Assistant</h3>
                <span>Your intelligent food companion</span>
              </div>

              <span className="ai-tag">AI POWERED</span>
            </div>

            <div className="messages">
              {messages.map((item, index) => (
                <div
                  key={index}
                  className={`message-row ${item.role}`}
                >
                  {item.role === "assistant" && (
                    <div className="small-avatar">✦</div>
                  )}

                  <div className="message-bubble">
                    {item.text}
                  </div>
                </div>
              ))}

              {loading && connected && (
                <div className="typing">
                  Genie is thinking...
                </div>
              )}
            </div>

            <form
              className="message-form"
              onSubmit={sendMessage}
            >
              <input
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                placeholder={
                  connected
                    ? "Ask Genie to find or order something..."
                    : "Set up your profile to start chatting"
                }
                disabled={!connected || loading}
              />

              <button
                type="submit"
                disabled={
                  !connected || loading || !message.trim()
                }
              >
                ↑
              </button>
            </form>

            {error && connected && (
              <p className="error-message chat-error">
                {error}
              </p>
            )}

            <div className="suggestions">
              <span>TRY ASKING</span>

              <button
                type="button"
                disabled={!connected}
                onClick={() =>
                  setMessage("Find vegetarian restaurants in Hyderabad")
                }
              >
                Find restaurants
              </button>

              <button
                type="button"
                disabled={!connected}
                onClick={() =>
                  setMessage("Show me dishes under my budget")
                }
              >
                Budget-friendly food
              </button>

              <button
                type="button"
                disabled={!connected}
                onClick={() => setMessage("Show my cart")}
              >
                View my cart
              </button>
            </div>

          </div>
        </section>

        <aside className="sidebar">

          <div className="sidebar-card">
            <div className="sidebar-title">
              <div>
                <span className="eyebrow">YOUR ORDER</span>
                <h3>Shopping cart</h3>
              </div>

              <span className="cart-icon">🛍</span>
            </div>

            {!connected ? (
              <div className="empty-cart">
                <span>🛒</span>
                <h4>Your cart awaits</h4>

                <p>
                  Connect your profile and ask Genie to add your favourite dishes.
                </p>
              </div>
            ) : (
              <>
                {cartItems.length === 0 ? (
                  <div className="empty-cart">
                    <span>🛒</span>
                    <h4>Your cart is empty</h4>

                    <p>
                      Ask Genie to find something delicious.
                    </p>
                  </div>
                ) : (
                  <div className="cart-items">
                    {cartItems.map((item, index) => (
                      <div
                        className="cart-item"
                        key={item.dish_id || index}
                      >
                        <div>
                          <strong>
                            {item.dish_name || item.name}
                          </strong>

                          <p>Quantity: {item.quantity}</p>
                        </div>

                        <strong>
                          ₹
                          {Number(
                            item.subtotal ?? item.price ?? 0
                          ).toFixed(2)}
                        </strong>
                      </div>
                    ))}
                  </div>
                )}

                <button
                  className="secondary-button"
                  onClick={refreshCart}
                  type="button"
                >
                  Refresh cart
                </button>

                <div className="cart-total">
                  <span>Total</span>

                  <strong>
                    ₹
                    {Number(
                      cartData?.total ??
                      cartData?.total_amount ??
                      0
                    ).toFixed(2)}
                  </strong>
                </div>
              </>
            )}
          </div>

          <div className="sidebar-card safety-card">
            <div className="safety-icon">🛡️</div>

            <h3>Your safety comes first</h3>

            <p>
              Genie checks your dietary preferences, allergens and budget
              before helping you order.
            </p>

            {connected && (
              <div className="profile-summary">
                <span>{profile.diet}</span>
                <span>{profile.city}</span>
                <span>₹{profile.budget} budget</span>
              </div>
            )}
          </div>

          <div className="sidebar-footer">
            <span>✦ TWIGGY GENIE</span>
            <p>Smart food choices. Seamless ordering.</p>
          </div>

        </aside>
      </main>
    </div>
  );
}
