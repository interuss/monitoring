from monitoring.monitorlib.expressions.types import ASTExpression


class FlightApplicabilityExpression(ASTExpression):
    """Expression that evaluates to true for a flight that is applicable for inclusion in the metric.

    Available symbols:
     * flight.op_intent.id: ID of the operational intent (or None for no operational intent).
     * flight.op_intent.manager: Manager of the operational intent (or None for no operational intent manager).
    """

    pass
