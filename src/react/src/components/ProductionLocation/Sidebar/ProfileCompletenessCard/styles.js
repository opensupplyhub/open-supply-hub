import supplyChainStyles from '../SupplyChain/styles';
import profileCompletenessStyles from '../../ProfileCompleteness/styles';

/*
Supply Chain Network's card styles, so the two sidebar cards match, plus
the level indicator's own styles.
*/
export default theme => {
    const card = supplyChainStyles(theme);
    const indicator = profileCompletenessStyles(theme);
    const spacing = theme.spacing.unit ?? 8;

    return Object.freeze({
        ...indicator,
        container: Object.freeze({
            ...card.container,
            [theme.breakpoints.down('sm')]: {
                display: 'none',
            },
        }),
        title: Object.freeze({
            ...card.title,
            marginBottom: 0,
        }),
        titleRow: Object.freeze({
            display: 'flex',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: `${spacing}px`,
            marginBottom: spacing * 1.5,
        }),
        beta: indicator.headerBeta,
        level: Object.freeze({
            marginBottom: spacing,
        }),
        subtitle: card.subtitle,
        triggerButton: card.triggerButton,
    });
};
