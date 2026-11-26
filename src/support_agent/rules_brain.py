from support_agent.schema import Decision

NEEDS_ORDER = ["track_order", "delivery_period", "cancel_order", "change_order",
               "get_refund", "track_refund"]

ERROR_REPLIES = {
    "order_not_found": "I couldn't find order {order_id}. Could you check the order number?",
    "not_delivered": "This order is still {status}, so it can't be refunded yet. "
                     "Refunds are possible once it is delivered.",
    "outside_refund_window": "Sorry, this order was delivered {days_since_delivery} days ago. "
                             "Refunds are only possible within {window_days} days of delivery.",
    "already_refunded": "This order has already been fully refunded "
                        "({refunded_amount} in total), so there is nothing left to refund.",
    "more_than_remaining": "That is more than what is left to refund. "
                           "The most I can refund on this order is {remaining}.",
    "invalid_amount": "The refund amount must be more than zero.",
    "cannot_cancel_after_shipping": "This order is already {status}, so it can't be cancelled. "
                                    "Once it arrives you can ask for a refund.",
    "already_cancelled": "This order is already cancelled.",
}


def reply(text):
    return Decision("reply", reply=text)


def tool(name, **args):
    return Decision("tool", tool=name, args=args)


def describe_order(order):
    text = f"Order {order['order_id']} ({order['item']}) is {order['status']}."
    if order["status"] == "delivered":
        text += f" It was delivered on {order['delivered_date']}."
        if order["late_delivery"]:
            text += " It arrived later than estimated, sorry about that."
    elif order["status"] in ["processing", "shipped"]:
        text += f" Estimated delivery: {order['estimated_delivery_date']}."
    return text


def decide(context):
    if context["tool_results"]:
        return after_tool(context, context["tool_results"][-1])

    intent = context["intent"]
    order_id = context["order_id"]
    config = context["config"]

    if intent in ["contact_human_agent", "contact_customer_service"]:
        return Decision("escalate", reply="customer asked for a human")
    if intent == "small_talk":
        return reply("Happy to help! Is there anything else about an order, a refund or a complaint?")
    if intent == "check_refund_policy":
        return reply(f"You can get a refund within {config['refund_window_days']} days of delivery. "
                     f"Refunds above {config['max_auto_refund']:.2f} {config['currency']} "
                     "are reviewed by a human teammate.")
    if intent == "complaint":
        return tool("create_ticket", summary=context["message"], order_id=order_id)
    if intent in NEEDS_ORDER and not order_id:
        return reply("Sure, I can help with that. What is your order number? It looks like ORD-12345.")
    if intent in ["track_order", "delivery_period", "track_refund", "change_order"]:
        return tool("get_order", order_id=order_id)
    if intent == "cancel_order":
        return tool("cancel_order", order_id=order_id)
    if intent == "get_refund":
        if context["amount"]:
            return tool("issue_refund", order_id=order_id, amount=context["amount"])
        return tool("get_order", order_id=order_id)
    return reply("I can help with orders, refunds and complaints. "
                 "For anything else, please check your account settings or ask for a human agent.")


def after_tool(context, last):
    name = last["tool"]
    result = last["result"]
    if not result["ok"]:
        template = ERROR_REPLIES.get(result["error"], "Sorry, something went wrong with that request.")
        return reply(template.format(**{**last["args"], **result}))

    if name == "get_order":
        order = result["order"]
        remaining = round(order["amount"] - order["refunded_amount"], 2)
        if context["intent"] == "get_refund":
            if remaining <= 0:
                return reply(ERROR_REPLIES["already_refunded"].format(**order))
            return tool("issue_refund", order_id=order["order_id"], amount=remaining)
        if context["intent"] == "track_refund":
            return reply(f"Order {order['order_id']} has {order['refunded_amount']:.2f} "
                         f"{order['currency']} refunded so far. Refunds reach your account "
                         "in 5 to 10 business days.")
        if context["intent"] == "change_order":
            return reply(describe_order(order) + " Orders can't be changed, but an order that "
                         "has not shipped can be cancelled.")
        return reply(describe_order(order))
    if name == "issue_refund":
        return reply(f"Done! I refunded {result['amount']:.2f} {result['currency']} for order "
                     f"{result['order_id']} (refund {result['refund_id']}). "
                     "It will reach you in 5 to 10 business days.")
    if name == "cancel_order":
        return reply(f"Order {result['order_id']} is now cancelled. You won't be charged.")
    if name == "create_ticket":
        return reply(f"I'm sorry about this. I opened ticket {result['ticket_id']} "
                     "and our team will look into it.")
    return reply("Done.")
